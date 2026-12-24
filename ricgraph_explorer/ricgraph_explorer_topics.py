# ########################################################################
#
# Ricgraph - Research in context graph
#
# ########################################################################
#
# MIT License
#
# Copyright (c) 2026 Rik D.T. Janssen
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# ########################################################################
#
# Ricgraph Explorer Topics functions.
#
# For more information about Ricgraph and Ricgraph Explorer,
# go to https://www.ricgraph.eu and https://docs.ricgraph.eu.
#
# ########################################################################
#
# Original version Rik D.T. Janssen, December 2026.
# Part of this code was written using Claude AI, Dec. 16, 2026.
#
# Redesign: type-ahead topic selector with "chips", built for a graph with
# > 4M nodes, > 12M edges, ~3000+ topics and topics with > 200k neighbors.
#
# ------------------------------------------------------------------------
# DESIGN OVERVIEW
# ------------------------------------------------------------------------
# 1. The list of topics (~3000 strings plus a degree per topic) is loaded
#    ONCE and cached in memory (see _ensure_topics_loaded()). It is never sent
#    to the browser in full.
# 2. The browser asks /topicspage/suggest while the user types. The server
#    filters the cached list in memory. When topics have already been
#    selected, only topics that occur together with the selection are
#    suggested. Finding those needs one database query per selection (see
#    _find_related_topics()), and the answer is cached, so there is still no
#    database call per keystroke.
# 3. The browser asks /topicspage/count when the selection changes, to show
#    "Show N items" on the button. This is one capped Cypher
#    query with a timeout.
# 4. The results (neighbors of the topics, then person-root nodes) are each found with ONE
#    Cypher query that starts at the topic with the smallest degree and
#    stops at a LIMIT.
# 5. The form is still a plain GET with repeated ?topic=... parameters, so
#    URLs stay shareable and bookmarkable.
# 6. /topicspage/count results and the related topics are kept in the Ricgraph
#    cache (ricgraph_cache.py), which uses Memcached when it is configured in
#    ricgraph.ini. Memcached is shared by all Gunicorn workers, so a follow-up
#    request that is handled by another worker still finds the answer. (Without
#    Memcached, ricgraph_cache.py falls back to a cache per process.) The database
#    is static, so these never go stale. /topicspage/suggest answers
#    may be cached by the browser. When the page is loaded with topics already
#    selected, the page itself passes the result count to the browser,
#    so the browser does not ask for it again.
# 7. The page works with one kind of topic at a time (URL parameter name, for
#    example TOPIC or SDG). The list of topics (per process) and all caches are kept per kind
#    of topic, so a TOPIC and an SDG with the same value never mix.
#
# ------------------------------------------------------------------------
# TERMINOLOGY
# ------------------------------------------------------------------------
# In this file, a "neighbor" is a node that is directly connected to a TOPIC
# node. A neighbor is for example a DOI node, but it can be any kind of node.
# The neighbors of the selected topics are what this page shows. In texts that
# the user sees, a neighbor is called an "item".
# A "topic" is a node with category 'topic'. The name of that node is the kind of
# topic ('TOPIC', 'SDG'). A topic is identified by its kind and its value, which is
# exactly what its _key encodes (value|name). So a TOPIC and an SDG with the same
# value are different nodes with different keys.
#
# ------------------------------------------------------------------------
# ASSUMPTIONS ABOUT THE GRAPH MODEL
# ------------------------------------------------------------------------
# A1. (confirmed) All nodes have the label RicgraphNode with properties name, category,
#     value and _key.
# A2. (confirmed) Topic nodes have category='topic'. Their name is the kind of
#     topic, for example 'TOPIC' (the subject of an item) or 'SDG' (a sustainable
#     development goal). Every kind of topic works in the
#     same way. The page works with ONE kind at a time, given by the URL parameter
#     name.
# A3. (confirmed) A topic node is DIRECTLY connected to its neighbors: the nodes
#     that carry that topic. These are DOI nodes, but also other kinds of nodes.
#     See A8 for the number of relationships of such a link.
# A4. (confirmed) A neighbor is DIRECTLY connected to its person-root nodes
#     (name='person-root'). This is also what get_all_personroot_nodes_id()
#     in Ricgraph does: it takes the direct neighbors with that name.
# A5. (confirmed) Neo4j 5.x (COUNT { } subqueries, EXISTS { } subqueries, elementId()).
#     The original code already uses element_id on Node objects, which
#     points to a Neo4j 5 driver.
# A6. (confirmed) Ricgraph creates indexes on RicgraphNode(_key), (name), (category) and
#     (value), see ricgraph_create_indexes() in ricgraph_cypher.py.
# A7. (confirmed) A topic is only connected to relevant nodes: never to another
#     topic, and never to a node that is not relevant. So every neighbor of a
#     topic is a result, and there is no need to filter neighbors on their name.
# A8. (confirmed) Ricgraph stores every link between two nodes as TWO directed
#     relationships, one in each direction (it creates both, "Neo4j only allows
#     directed graphs", see create_two_nodes_and_edge() in ricgraph_graphdb.py).
#     A check on a topic gave: all relationships 6, outgoing 3, incoming 3. So a
#     pattern without direction, such as (a)--(b), finds every neighbor TWICE, and
#     a directed pattern, such as (a)-->(b), finds it once. We use directed
#     patterns, and the degree of a topic is its number of outgoing relationships.
#     Ricgraph's own get_all_neighbor_nodes_id() also uses a directed pattern.
#
# About _key: it is the composite key of a node, created by
# create_ricgraph_key(name, value) = value.lower() + '|' + name.lower(),
# for example 'climate change|topic'. It is indexed, so a lookup on _key is
# a single index seek. Because it is lowercase, a topic is found regardless
# of the case of the value in the URL. We use _key for every lookup of ONE
# specific topic, and name and category only to list all topics of one kind.
#
# Prefix a query with PROFILE in Neo4j Browser to see the plan and db hits.
#
# ########################################################################


import hashlib
import html as html_lib
import json
import re
import time
from typing import Dict, List, Optional, Tuple, cast, LiteralString

from flask import Blueprint, request, jsonify, Response
from neo4j import Query
from neo4j.graph import Node

from ricgraph import (ricgraph_databasename,
                      create_ricgraph_key, PERSON_NAME_PERSON_ROOT)
from ricgraph.ricgraph_cache import (ricgraph_cache_item_create,
                                     ricgraph_cache_item_read,
                                     ricgraph_cache_item_delete_key)
from ricgraph_explorer_constants import (TABLE_RESEARCH_OUTPUT_COLUMNS,
                                         TABLE_DETAIL_COLUMNS,
                                         DISCOVERER_MODE_DETAILS,
                                         MAX_ITEMS_TO_RETURN,
                                         field_button_width)
from ricgraph_explorer_constants import (html_body_start, html_body_end,
                                         button_style, button_width)
from ricgraph_explorer_init import get_ricgraph_explorer_global
from ricgraph_explorer_html import (get_html_for_cardstart, get_html_for_cardend,
                                    get_page_title, get_message,
                                    get_you_searched_for_card,
                                    get_page_footer)
from ricgraph_explorer_utils import (get_url_parameter_list, get_url_page_params,
                                     get_url_query_params)
from ricgraph_explorer_table import get_regular_table

_topicspage_bp = Blueprint(name='topicspage', import_name=__name__)


# Should be moved to ricgraph_explorer_constants.py

# The category of all kinds of topics.
TOPIC_CATEGORY = 'vocabulary'

# Maximum number of topics a user can select.
TOPIC_MAX_SELECTED = 10

# Number of characters the user must type before suggestions are requested.
TOPIC_MIN_CHARS_FOR_SUGGESTIONS = 2

# Maximum number of suggestions returned to the browser.
TOPIC_MAX_SUGGESTIONS = 15

# The count shown on the search button is capped. The query stops after
# TOPIC_COUNT_CAP + 1 matches, and the UI then shows "1,000+".
TOPIC_COUNT_CAP = 1000

# Interactive count query must not run longer than this. If it does, the UI
# shows "Show items" without a number.
TOPIC_COUNT_TIMEOUT_SECONDS = 5

# The browser may reuse a suggestion answer for this many seconds, for example
# when the user backspaces to text they typed before.
TOPIC_SUGGEST_BROWSER_CACHE_SECONDS = 60

# Maximum number of neighbors that are scanned to find the related topics. It keeps
# the query fast for broad selections (topics with > 200k neighbors). The
# trade-off is that for a very broad selection (more neighbors than this) the list
# of related topics may miss rare topics, and the numbers are counted in a
# sample of the neighbors. The dropdown then shows the numbers with a ~ to say that
# they are approximate.
TOPIC_RELATED_MAX_NEIGHBORS = 5000

# The related topics query must not run longer than this. If it does, the
# dropdown falls back to suggesting all topics, as if nothing was selected.
TOPIC_RELATED_TIMEOUT_SECONDS = 3

# If the related topics query failed or timed out, that is remembered for this
# many seconds (so every keystroke does not wait for the timeout again), and
# after that the query is tried again. A timeout can be caused by a cold
# database cache the first time, so it must not be remembered forever.
TOPIC_RELATED_FAILURE_RETRY_SECONDS = 60


# Should stay in this file.
# ########################################################################
# Various topic caches
# ########################################################################
# Cache 1.
# The two dicts _topics and _degree_by_value below are deliberately NOT in the Ricgraph
# cache. They are read-only and are loaded once per process (so once per Gunicorn
# worker) by _ensure_topics_loaded(). They are used on every keystroke, and
# fetching and deserializing ~3000 topics (about 375 KB) from Memcached for
# every keystroke would be slower than the one-time load per worker.
#
# A dict that maps the name of a kind of topic (for example 'TOPIC' or 'SDG') to
# a list of dicts, sorted on lowercase value.
# That list has one dict per topic of that kind, with its value, a lowercase
# version of the value, and its degree, sorted alphabetically and used to
# produce the type-ahead suggestions.
_topics: Dict[str, List[dict]] = {}

# Cache 2.
# A dict that maps the name of a kind of topic to a dict that maps each topic's
# value to its degree, so _build_neighbor_match() can quickly find the rarest
# selected topic.
_degree_by_value: Dict[str, Dict[str, int]] = {}

# Cache 3.
# Cache for the count of neighbors for a selection of topics.
# It lives in the Ricgraph cache (ricgraph_cache.py), under a key that is made by
# _make_cache_key() from the kind of topic and the sorted selected topics. The
# kind of topic is part of the key, because a TOPIC and an SDG can have the
# same value. The cached value is a dict {'count': number of neighbors, or None
# if the query failed or timed out}. It lets _count_neighbors_for_topics() skip
# the database query when the same selection comes up again, also when the
# request is handled by another Gunicorn worker.
#
# This is what it does.
# 1. The button shows a number
# When you pick topics, the button changes to something like "Show 42
# items". To get that number, the browser asks the server how many items
# the selection has, and the server asks the database. For broad topics this
# can take a moment, and meanwhile the user sees "Counting matching
# items...". The cache saves users from waiting twice for the same answer when
# they add and remove topics. Everything still works without it.
#
# An example.
# a. You pick climate change and machine learning. The status line says
# "Counting..." for a second or two, then the button shows "Show 42 items".
# The server asked the database and remembered the answer, 42, for
# this exact pair of topics.
# b. You add energy. This is a new selection, so the server asks the database
# again, and you wait again. The answer is 7.
# c. You think 7 is too few and remove energy. Your selection is the same pair as
# in step (a), so the number appears instantly.
# d. Later, another user picks the same two topics (possibly on another
# Gunicorn worker) and also gets the number instantly.
TOPIC_CACHE_PREFIX_COUNT = 'ricgraph_explorer_topics_count_'

# Cache 4.
# Cache for the related topics of a selection of topics. It lives in the Ricgraph
# cache (ricgraph_cache.py), under a key made by _make_cache_key() from the kind
# of topic and the sorted selected topics. The cached value is a dict
# {'related': {topic value: number of neighbors it shares with the selection},
#  'approximate': True if the selection has more than TOPIC_RELATED_MAX_NEIGHBORS
# neighbors, so that the numbers were counted in a sample}. It lets
# _find_related_topics() skip the database query when the same selection comes
# up again, also when the request is handled by another Gunicorn worker.
#
# This is what it does.
# 1. You pick climate change. You type 'ene' in the search field. The server
# asks the database which topics occur together with climate change, and
# remembers the answer. This takes a moment (the first time).
# 2. You type 'ener', 'energ', ... Each keystroke asks the server for
# suggestions, but the selection has not changed, so the answer comes from
# the cache and the dropdown is instant.
# 3. You remove climate change and select it again. The selection is the same
# as in step 1, so there is no waiting either.
#
# Like the count cache, the database is static, so there is no expiry time.
TOPIC_CACHE_PREFIX_RELATED = 'ricgraph_explorer_topics_related_'

# Cache 5.
# Failures of the related topics query are not kept under TOPIC_CACHE_PREFIX_RELATED,
# because they are only remembered for TOPIC_RELATED_FAILURE_RETRY_SECONDS. They
# are kept under this prefix, as a dict {'failed_at': time.time() of the failure}.
TOPIC_CACHE_PREFIX_RELATED_FAILED = 'ricgraph_explorer_topics_related_failed_'
# End of all caches.



# Should be moved to ricgraph_explorer_cypher.py.
def load_topics_degrees(topic_name: str) -> Tuple[List[dict], Dict[str, int]]:
    """Read all topics of one kind (for example 'TOPIC' or 'SDG') with their degree from Ricgraph.
    Note that these will never change in a run of Ricgraph Explorer
    (only after a new harvest).

    CYPHER QUERY 1: all topics with their degree (= number of neighbors).

    Purpose:
      Fill the in-memory topic cache used for type-ahead suggestions and for
      choosing the "rarest" topic in the search queries.

    Why this shape:
      - MATCH on name=$topic_name AND category=$topic_category uses the index on name
        (assumption A6) and touches only the topics of this kind (for example ~3000
        nodes), not the 4M+ nodes.
      - COUNT { (t)-->() } is a COUNT subquery. For a bare relationship count
        on one node, Neo4j reads the node's degree from its relationship
        chain / degree store instead of traversing 200k relationships, so
        this is fast even for huge topics. (A MATCH (t)-[r]->() ... count(r)
        can be slower because it may expand every relationship.)
      - Only OUTGOING relationships are counted (-->). Ricgraph stores every link
        as two directed relationships (A8), so counting both directions (--)
        would give TWICE the number of neighbors.
      - The degree is the number of neighbors of the topic. So it is the number
        of items found when only this topic is selected. It is used for
        (a) ranking suggestions by popularity, (b) the number in the dropdown,
        and (c) choosing the rarest topic.
      - DISTINCT is not needed: (name, category, value) identifies a topic
        node, but we keep a Python-side dict keyed on value anyway.

    Cost: ~3000 index lookups + 3000 degree reads.

    :param topic_name: the kind of topic, for example 'TOPIC' or 'SDG'.
    :return: tuple (topics, degree_by_value). topics is a list of dicts
        {'value', 'value_lc', 'degree'}, sorted case-insensitively.
    """
    graph = get_ricgraph_explorer_global(name='graph')
    if graph is None:
        print('load_topics_degrees(): Error: graph has not been initialized or opened.')
        return [], {}

    cypher_query = 'MATCH (node:RicgraphNode) '
    cypher_query += 'WHERE node.name=$topic_name AND node.category=$topic_category '
    cypher_query += 'RETURN node.value AS value, COUNT{(node)-->()} AS degree '
    records, _, _ = graph.execute_query(query_=cypher_query,
                                        topic_name=topic_name,
                                        topic_category=TOPIC_CATEGORY,
                                        database_=ricgraph_databasename())
    if len(records) == 0:
        print('load_topics_degrees(): Error, could not load topics and their degrees for name '
              + topic_name + '.')
        return [], {}

    topics: List[dict] = []
    degree_by_value: Dict[str, int] = {}
    for record in records:
        value = record['value']
        degree = int(record['degree'] or 0)
        topics.append({'value': value, 'value_lc': value.lower(), 'degree': degree})
        degree_by_value[value] = degree

    topics.sort(key=lambda x: x['value_lc'])
    return topics, degree_by_value


# Should be moved to ricgraph_explorer_cypher.py.
def _build_neighbor_match(topic_name: str, selected_topics: List[str]) -> Tuple[str, dict]:
    """Build the MATCH/WHERE part of the "neighbors that have ALL topics" query.

    CYPHER QUERY 2: neighbors that carry ALL selected topics.

    Example for topics [A, B, C], where A has the lowest degree:

        MATCH (rarest:RicgraphNode {_key: $rarest_key})
        MATCH (rarest)-->(neighbor:RicgraphNode)
        WHERE EXISTS { (neighbor)-->(:RicgraphNode {_key: $other_key_0}) }
          AND EXISTS { (neighbor)-->(:RicgraphNode {_key: $other_key_1}) }

    Why this shape (this is the core of the performance work):
      - START AT THE RAREST TOPIC (lowest degree, taken from the cache). The
        work is then bounded by the degree of the smallest selected topic,
        not the largest. Selecting a 200k topic plus a 300-neighbor topic costs
        ~300 steps, not 200k.
      - THE ANCHOR IS FOUND ON _key. _key is indexed (A6) and unique per node,
        so this is one index seek that returns exactly one node. A topic is identified
        by its name (the kind, for example 'TOPIC' or 'SDG') and its value, and that is exactly what _key
        encodes, so name and category do not need to be repeated.
      - THE OTHER TOPICS ARE CHECKED FROM THE NEIGHBOR SIDE with EXISTS { }.
        A neighbor (for example a DOI) has few edges (a handful of topics,
        authors, ...), so "does this neighbor have topic X?" costs a few edge
        lookups. Checking from the topic side would mean searching through the
        200k edges of X. This assumes that neighbors have few edges. If a
        neighbor can have very many edges, this check is more expensive for it.
        The inner node is identified on _key too, so any other node next to
        the neighbor is rejected on one property comparison.
      - EXISTS { } stops at the first match and does not multiply rows, so
        there is no row explosion and no need for DISTINCT per topic.
      - Topic keys are PARAMETERS ($rarest_key, $other_key_0, ...), never
        concatenated into the query text, so there is no Cypher injection.
        Only the NUMBER of EXISTS clauses is dynamic (at most TOPIC_MAX_SELECTED - 1).
      - The patterns are DIRECTED (-->). Ricgraph stores every link in both
        directions (A8), so (rarest)-->(neighbor) finds each neighbor exactly
        once. A pattern without direction (--) would find every neighbor twice
        and read twice as many relationships.
      - There is no filter on the name or category of the neighbor: every
        neighbor of a topic is a result (A7).
      - The database does the AND, and it can stop early via LIMIT in the caller.
      - The key is lowercase (see create_ricgraph_key()), so a topic is found
        whatever the case of the value that was used in the URL.

    If the topic does not exist the anchor MATCH returns no rows, which is
    the correct AND result (empty).

    :param topic_name: the kind of topic, for example 'TOPIC' or 'SDG'.
    :param selected_topics: topic values (at least one).
    :return: tuple (cypher_match_text, parameters).
    """
    degree_by_value = _degree_by_value.get(topic_name, {})
    ordered = sorted(selected_topics,
                     key=lambda v: degree_by_value.get(v, float('inf')))
    rarest = ordered[0]
    others = ordered[1:]

    cypher_query = 'MATCH (rarest:RicgraphNode {_key: $rarest_key}) '
    cypher_query += 'MATCH (rarest)-->(neighbor:RicgraphNode) '
    params: dict = {'rarest_key': create_ricgraph_key(name=topic_name, value=rarest)}

    conditions = []
    for i, topic_value in enumerate(others):
        param_name = 'other_key_' + str(i)
        params[param_name] = create_ricgraph_key(name=topic_name, value=topic_value)
        conditions.append('EXISTS { (neighbor)-->(:RicgraphNode {_key: $' + param_name + '}) }')
    if len(conditions) > 0:
        cypher_query += 'WHERE ' + ' AND '.join(conditions) + ' '

    return cypher_query, params


# Should be moved to ricgraph_explorer_cypher.py.
def _count_neighbors_for_topics(topic_name: str, selected_topics: List[str]) -> Optional[int]:
    """Count neighbors matching ALL topics, stopping after TOPIC_COUNT_CAP + 1.

    CYPHER QUERY 3: capped count for the "Show N items" button.

        <match from _build_neighbor_match()>
        WITH DISTINCT neighbor LIMIT $cap_plus_one
        RETURN count(neighbor) AS nr

    Why this shape:
      - LIMIT inside the pipeline (before count) makes Neo4j stop expanding
        as soon as TOPIC_COUNT_CAP + 1 neighbors have been found. For a broad
        selection this takes milliseconds, whereas an uncapped count(neighbor)
        over a 200k topic would touch 200k+ relationships.
      - We ask for TOPIC_COUNT_CAP + 1 so the caller can tell "exactly 1000" from
        "more than 1000" (shown as "1,000+").
      - DISTINCT is a safeguard against a neighbor being reached twice (for
        instance if a link had duplicate relationships), so the count cannot
        be too high.
      - A server-side transaction timeout (TOPIC_COUNT_TIMEOUT_SECONDS), set by
        wrapping the query text in a Neo4j Query object, guards the
        interactive endpoint: worst case is a missing number in the UI, not
        a hung page.

    Caching:
      - The result is kept in the Ricgraph cache (ricgraph_cache.py), keyed on the
        kind of topic and the sorted topics (see _make_cache_key()).
        Adding and removing the same chip several times, or two users
        looking at the same selection, then costs one query. With Memcached
        configured, the cache is shared by all Gunicorn workers, so it does
        not matter which worker handles the next request.
      - The database is static, so a cached count never goes stale, and there
        is no expiry time. The size of the cache is managed by Memcached.
      - A failure or timeout (None) is cached too, otherwise every chip click
        on a selection that is too slow would wait for the timeout again.

    :param topic_name: the kind of topic, for example 'TOPIC' or 'SDG'.
    :param selected_topics: topic values (at least one).
    :return: count (max TOPIC_COUNT_CAP + 1), or None if the query failed or timed
        out, or if the graph is not available.
    """
    if len(selected_topics) == 0:
        return 0

    cache_key = _make_cache_key(TOPIC_CACHE_PREFIX_COUNT,
                                topic_name,
                                selected_topics)
    # ricgraph_cache_item_read() returns '' if the key is not in the cache.
    cached = ricgraph_cache_item_read(key=cache_key)
    if isinstance(cached, dict) and 'count' in cached:
        return cached['count']

    graph = get_ricgraph_explorer_global(name='graph')
    if graph is None:
        print('_count_neighbors_for_topics(): Error: graph has not been initialized or opened.')
        return None

    match_text, params = _build_neighbor_match(topic_name, selected_topics)
    cypher_query = match_text
    cypher_query += 'WITH DISTINCT neighbor LIMIT $cap_plus_one '
    cypher_query += 'RETURN count(neighbor) AS nr '

    # Why the count needs a timeout
    # The count runs every time the user adds or removes a chip, while they
    # wait for the button label. For a selection of broad topics that rarely
    # occur together, Neo4j may have to walk a very large number of neighbors and
    # may never reach 1,000 matches. Without a time limit that query could run
    # for a long time, and each chip click could start another one. With the
    # limit, the worst case is "The number of items could not be determined.
    # You can still search." and the user can still press the button.
    # It's also why the except branch exists, since a timeout raises an
    # exception, and why None is cached, so the same slow selection doesn't
    # wait 5 seconds again.
    try:
        query = Query(cast(LiteralString, cypher_query),
                      timeout=TOPIC_COUNT_TIMEOUT_SECONDS)
        records, _, _ = graph.execute_query(query_=query,
                                            cap_plus_one=TOPIC_COUNT_CAP + 1,
                                            **params,
                                            database_=ricgraph_databasename())
    except Exception as e:
        print('\n_count_neighbors_for_topics(): Error or timeout: ' + str(e) + '\n')
        ricgraph_cache_item_create(key=cache_key, value={'count': None})
        return None

    nr = 0 if len(records) == 0 else int(records[0]['nr'])
    ricgraph_cache_item_create(key=cache_key, value={'count': nr})
    return nr


# Should be moved to ricgraph_explorer_cypher.py.
def _find_neighbors_for_topics(topic_name: str,
                               selected_topics: List[str],
                               max_nr_items: int = MAX_ITEMS_TO_RETURN) -> Tuple[List[Node], bool]:
    """Find neighbors that match ALL selected topics (AND relation).

    CYPHER QUERY 4: the neighbors themselves.

        <match from _build_neighbor_match()>
        RETURN DISTINCT neighbor LIMIT $limit_plus_one     (no LIMIT if max_nr_items is 0)

    Why this shape:
      - Same rarest-first / EXISTS strategy as query 2 (see
        _build_neighbor_match()).
      - LIMIT in the database: at most (max_nr_items + 1) full nodes ever cross
        the network, not 200k.
      - We ask for ONE EXTRA row. If it comes back, we know there are more
        results than we show ("truncated"), without running a second count
        query. The truncated flag is also used for the number on the button.
      - NO "ORDER BY neighbor.value" in the database. Sorting forces Neo4j to find
        ALL matches first (up to 200k for broad selections) and then take
        the top N, which kills the benefit of LIMIT. Trade-off: when results
        are truncated, the shown subset is arbitrary (not the alphabetically
        first N). We sort the shown subset in Python, which is cheap.
        If a stable "first N alphabetically" is required, add
        "ORDER BY neighbor.value" and accept the cost for broad selections.
      - max_nr_items = 0 means "no limit", like everywhere in Ricgraph Explorer.
        The query then has no LIMIT and returns ALL neighbors of the selection.
        For a selection of broad topics (topics with > 200k neighbors) that can
        be very slow, use a lot of memory and run into the timeout of the web
        server.

    :param topic_name: the kind of topic, for example 'TOPIC' or 'SDG'.
    :param selected_topics: topic values.
    :param max_nr_items: maximum number of neighbors to return, 0 means no limit.
    :return: tuple (neighbor_nodes, truncated). truncated is True if more
        neighbors exist than were returned. It is always False if max_nr_items is 0.
    """
    if len(selected_topics) == 0:
        return [], False

    graph = get_ricgraph_explorer_global(name='graph')
    if graph is None:
        print('_find_neighbors_for_topics(): Error: graph has not been initialized or opened.')
        return [], False

    match_text, params = _build_neighbor_match(topic_name, selected_topics)
    cypher_query = match_text
    cypher_query += 'RETURN DISTINCT neighbor '
    if max_nr_items > 0:
        # One extra row, to find out if there are more results than we return.
        cypher_query += 'LIMIT $max_nr_items_plus_one '
    records, _, _ = graph.execute_query(query_=cypher_query,
                                        max_nr_items_plus_one=max_nr_items + 1,
                                        **params,
                                        database_=ricgraph_databasename())
    if len(records) == 0:
        return [], False

    neighbor_nodes = [record['neighbor'] for record in records]
    truncated = False
    if 0 < max_nr_items < len(neighbor_nodes):
        truncated = True
        neighbor_nodes = neighbor_nodes[:max_nr_items]
    neighbor_nodes.sort(key=lambda n: (n['value'] or '').lower())
    return neighbor_nodes, truncated


# Should be moved to ricgraph_explorer_cypher.py.
def _find_personroots_for_neighbors(neighbor_nodes: List[Node],
                                    max_nr_items: int = MAX_ITEMS_TO_RETURN) -> List[Node]:
    """Find all person-root nodes connected to a list of neighbors.

    CYPHER QUERY 5: person-root nodes connected to a set of neighbors.

    Purpose:
      Replace "one get_all_personroot_nodes_id() query per neighbor" (up to
      thousands of round trips) by ONE query for the whole neighbor set.

    Why this shape:
      - A neighbor is DIRECTLY connected to its person-root nodes (assumption A4,
        confirmed). That is also what get_all_personroot_nodes_id() does: it
        takes the neighbors with name 'person-root' (with a directed pattern, like
        we do, see A8). So the pattern is a single hop, (neighbor)-->(person-root),
        and no longer needs a branch that goes through a person identifier node.
      - elementId(neighbor) IN $neighbor_ids: Neo4j turns this into a direct node seek
        per id (NodeByElementIdSeek). No label scan, no property scan.
      - The name 'person-root' is passed as a parameter ($personroot_name) from
        Ricgraph's own constant PERSON_NAME_PERSON_ROOT, not typed here.
      - The hop starts at a neighbor, which has few edges, and never visits a topic
        node. So the cost is (number of neighbors) x (edges per neighbor), independent
        of the degree of the topics (up to 200k).
      - WITH DISTINCT removes duplicate person-roots (one person-root can be
        connected to many of the neighbors) BEFORE sorting, so fewer rows are
        sorted. The ORDER BY is in a separate RETURN, because after
        "RETURN DISTINCT" an ORDER BY can only use what was projected.
      - Sorting is fine here: the set comes from the neighbors that are shown (at
        most max_nr_items of them, unless that is 0), not from a topic with
        200k neighbors.
      - toLower() makes the order case-insensitive.
      - $limit protects the page from an overly large table. It is only used
        if max_nr_items > 0. With max_nr_items = 0 ("no limit", like everywhere
        in Ricgraph Explorer) there is no LIMIT.

    :param neighbor_nodes: neighbors.
    :param max_nr_items: maximum number of person-root nodes to return, 0 means no limit.
    :return: list of person-root nodes, sorted case-insensitively on value.
    """
    if len(neighbor_nodes) == 0:
        return []
    neighbor_ids = [n.element_id for n in neighbor_nodes]
    if len(neighbor_ids) == 0:
        return []

    graph = get_ricgraph_explorer_global(name='graph')
    if graph is None:
        print('_find_personroots_for_neighbors(): Error: graph has not been initialized or opened.')
        return []

    cypher_query = 'MATCH (neighbor:RicgraphNode) '
    cypher_query += 'WHERE elementId(neighbor) IN $neighbor_ids '
    cypher_query += 'MATCH (neighbor)-->(pr:RicgraphNode {name: $personroot_name}) '
    cypher_query += 'WITH DISTINCT pr AS personroot '
    cypher_query += 'RETURN personroot '
    cypher_query += 'ORDER BY toLower(personroot.value) '
    if max_nr_items > 0:
        cypher_query += 'LIMIT $max_nr_items '
    records, _, _ = graph.execute_query(query_=cypher_query,
                                        neighbor_ids=neighbor_ids,
                                        personroot_name=PERSON_NAME_PERSON_ROOT,
                                        max_nr_items=max_nr_items,
                                        database_=ricgraph_databasename())
    if len(records) == 0:
        return []

    person_root_nodes = [record['personroot'] for record in records]
    return person_root_nodes


# Should be moved to ricgraph_explorer_cypher.py.
def _find_related_topics(topic_name: str,
                         selected_topics: List[str]) -> Optional[Tuple[Dict[str, int], bool]]:
    """Find topics that occur on neighbors that have ALL selected topics.

    CYPHER QUERY 6: topics related to the selected topics.

        <match from _build_neighbor_match()>
        WITH DISTINCT neighbor LIMIT $max_neighbors_plus_one
        WITH collect(neighbor) AS neighbors
        UNWIND neighbors[0..$max_neighbors] AS neighbor
        MATCH (neighbor)-->(t:RicgraphNode {name: $topic_name, category: $topic_category})
        WHERE NOT t.value IN $selected
        RETURN t.value AS value, count(DISTINCT neighbor) AS shared, size(neighbors) AS nr_scanned

    Purpose:
      Used by the dropdown (/topicspage/suggest). After the user has selected
      one or more topics, only topics that can still give results are
      suggested. Without this, the user could select a combination of topics
      that has no items.

    Why this shape:
      - SAME RAREST-FIRST STRATEGY AS _build_neighbor_match(): the neighbors are found
        starting at the selected topic with the lowest degree, and the other
        selected topics are checked from the neighbor side with EXISTS { }.
      - LIMIT (TOPIC_RELATED_MAX_NEIGHBORS + 1) BEFORE the second MATCH. A neighbor has
        few edges, so the cost of this query is about (number of neighbors scanned)
        x (edges per neighbor), and never depends on a topic with 200k neighbors.
      - THE EXTRA NEIGHBOR tells us if the selection is broader than
        TOPIC_RELATED_MAX_NEIGHBORS. collect() puts the neighbors in a list, size(neighbors) AS
        nr_scanned returns how many were found (at most TOPIC_RELATED_MAX_NEIGHBORS + 1),
        and only the first TOPIC_RELATED_MAX_NEIGHBORS of them are used (neighbors[0..$max_neighbors]).
        If nr_scanned > TOPIC_RELATED_MAX_NEIGHBORS the result is approximate: rare
        topics may be missing and the shared counts may be too low. The
        dropdown then shows the numbers with a ~.
      - THE SECOND HOP STARTS AT A NEIGHBOR, not at a topic. It never visits the
        edges of a large topic.
      - count(DISTINCT neighbor) is the number of neighbors of the selection that also
        have that topic. It is shown in the dropdown instead of the degree.
      - WHERE NOT t.value IN $selected: topics that are already selected are not
        suggested again. _search_topics() also does this, so this only saves
        sending them back.
      - name AND category are used for the topic nodes (like in
        load_topics_degrees()), so a node that is not a topic is rejected
        on a property comparison.
      - All values are PARAMETERS, so there is no Cypher injection.
      - A server-side transaction timeout (TOPIC_RELATED_TIMEOUT_SECONDS), set by
        wrapping the query text in a Neo4j Query object, guards the interactive
        endpoint: worst case is that the dropdown shows all topics.

    Caching:
      - The result is kept in the Ricgraph cache (ricgraph_cache.py), keyed on the kind of topic
        and the sorted topics, see the explanation at TOPIC_CACHE_PREFIX_RELATED. The
        database is static, so it never goes stale.
      - A failure or timeout is NOT kept under that key. It is remembered under
        TOPIC_CACHE_PREFIX_RELATED_FAILED for TOPIC_RELATED_FAILURE_RETRY_SECONDS, so that every
        keystroke on a selection that is too slow does not wait for the
        timeout again, and after that the query is tried again.

    :param topic_name: the kind of topic, for example 'TOPIC' or 'SDG'.
    :param selected_topics: topic values (at least one).
    :return: tuple (related, approximate). related is a dict
        {topic value: number of neighbors shared with the selection}. approximate
        is True if the numbers were counted in a sample (see above). The
        result is None if the query failed or timed out, or if the graph is
        not available. The caller then suggests all topics.
    """
    if len(selected_topics) == 0:
        return None

    cache_key = _make_cache_key(TOPIC_CACHE_PREFIX_RELATED,
                                topic_name,
                                selected_topics)
    failed_key = _make_cache_key(TOPIC_CACHE_PREFIX_RELATED_FAILED,
                                 topic_name,
                                 selected_topics)

    # ricgraph_cache_item_read() returns '' if the key is not in the cache.
    cached = ricgraph_cache_item_read(key=cache_key)
    if isinstance(cached, dict) and 'related' in cached:
        return cached['related'], bool(cached.get('approximate', False))

    failed = ricgraph_cache_item_read(key=failed_key)
    if isinstance(failed, dict) and 'failed_at' in failed:
        if time.time() - float(failed['failed_at']) < TOPIC_RELATED_FAILURE_RETRY_SECONDS:
            return None

    graph = get_ricgraph_explorer_global(name='graph')
    if graph is None:
        print('_find_related_topics(): Error: graph has not been initialized or opened.')
        return None

    match_text, params = _build_neighbor_match(topic_name, selected_topics)
    cypher_query = match_text
    cypher_query += 'WITH DISTINCT neighbor LIMIT $max_neighbors_plus_one '
    cypher_query += 'WITH collect(neighbor) AS neighbors '
    cypher_query += 'UNWIND neighbors[0..$max_neighbors] AS neighbor '
    cypher_query += 'MATCH (neighbor)-->(t:RicgraphNode {name: $topic_name, category: $topic_category}) '
    cypher_query += 'WHERE NOT t.value IN $selected '
    cypher_query += 'RETURN t.value AS value, count(DISTINCT neighbor) AS shared, size(neighbors) AS nr_scanned '

    # Why the related topics query needs a timeout
    # This query runs when the user types in the search field and the selection
    # has changed, while they wait for the dropdown. For a selection of broad
    # topics, the query may take long. Without a time limit, each new selection
    # could start a long query. With the limit, the worst case is that the
    # dropdown shows all topics. It's also why the except branch exists, since
    # a timeout raises an exception, and why the failure is remembered for a
    # short time, so the same slow selection doesn't wait 3 seconds again for
    # every keystroke.
    related: Dict[str, int] = {}
    approximate = False
    try:
        query = Query(cast(LiteralString, cypher_query),
                      timeout=TOPIC_RELATED_TIMEOUT_SECONDS)
        records, _, _ = graph.execute_query(query_=query,
                                            max_neighbors=TOPIC_RELATED_MAX_NEIGHBORS,
                                            max_neighbors_plus_one=TOPIC_RELATED_MAX_NEIGHBORS + 1,
                                            selected=list(selected_topics),
                                            topic_name=topic_name,
                                            topic_category=TOPIC_CATEGORY,
                                            **params,
                                            database_=ricgraph_databasename())
        for record in records:
            related[record['value']] = int(record['shared'])
            approximate = int(record['nr_scanned']) > TOPIC_RELATED_MAX_NEIGHBORS
    except Exception as e:
        print('\n_find_related_topics(): Error or timeout: ' + str(e) + '\n')
        ricgraph_cache_item_create(key=failed_key, value={'failed_at': time.time()})
        return None

    # It worked (this time): forget an earlier failure of the same selection.
    ricgraph_cache_item_delete_key(key=failed_key)
    ricgraph_cache_item_create(key=cache_key,
                               value={'related': related, 'approximate': approximate})
    return related, approximate


# ########################################################################
# HTML for the selector
# ########################################################################
# should be moved to ricgraph_explorer_javascript.py.
def get_topics_selector_javascript(max_topics: str,
                                   min_chars: str,
                                   count_cap: str) -> str:
    """This script was created by Claude AI, Dec. 16, 2026.

    JavaScript for the selector. Placeholders __X__ are replaced from Python.
    All text from the database is inserted with textContent / DOM methods,
    never with innerHTML, so topic names cannot inject HTML.

    The script makes the selector interactive after the page has loaded. It reads
    the selected topics from the hidden topic inputs inside the chips, so the
    server-rendered chips and the ones it adds later are treated the same way. When
    you type at least 2 characters, it waits 200 ms for a pause and then calls
    /topicspage/suggest with the typed text and the already selected topics. It
    turns the JSON answer into dropdown rows, with the typed part in bold and the
    approximate count on the right. It also ignores any answer that arrives out of
    order, so a slow reply for "cl" can't overwrite the newer reply for "clim". You
    can pick a suggestion with the mouse or the arrow keys and Enter, and Enter
    picks the top match instead of submitting the form while you are typing.
    Picking a topic adds a yellow chip with a hidden input, clears the field and
    closes the dropdown. Clicking the x on a chip removes it. After every change,
    the script updates the "n of 10 topics selected" counter and makes read-only the
    field at the maximum. It then waits 300 ms and calls /topicspage/count, which sets
    the button label ("Show 42 items", "Show 1,000+ items",
    or "No items") and the status message. All topic text is inserted
    with textContent rather than as HTML, so topic names can't inject markup.
    Backspace in an empty field removes the last chip. The dropdown closes when
    the field loses focus (for example with Tab). The dropdown is announced to
    screen readers with aria-activedescendant and aria-selected.

    :param max_topics: Maximum number of topics a user can select.
    :param min_chars: Number of characters the user must type
      before suggestions are requested.
    :param count_cap: The count shown on the search button is
      capped. The query stops after count_cap + 1 matches, and
      the UI then shows "1,000+".
    :return: HTML with the JavaScript embedded for the selector.
    """
    # Note that this is not an f string, as with other javascript functions.
    javascript = '''
        <script>
        (function () {
            var TOPIC_MAX_SELECTED = __MAX_TOPICS__;
            var MIN_CHARS = __MIN_CHARS__;
            var TOPIC_COUNT_CAP = __COUNT_CAP__;
            var SUGGEST_URL = '/topicspage/suggest';
            var COUNT_URL = '/topicspage/count';
            // The kind of topic (for example TOPIC or SDG) this page works with.
            var TOPIC_NAME = document.getElementById('topicForm').getAttribute('data-topic-name');
        
            var chipsEl = document.getElementById('topicChips');
            var inputEl = document.getElementById('topicSearchInput');
            var boxEl = document.getElementById('topicSuggestions');
            var counterEl = document.getElementById('topicCounter');
            var statusEl = document.getElementById('topicStatus');
            var submitEl = document.getElementById('topicSubmit');
            var wrapperEl = document.getElementById('topicSearchWrapper');
        
            var suggestions = [];
            var activeIndex = -1;
            var suggestionsFor = '';   // the typed text the suggestions on screen belong to
            var loadingTimer = null;   // shows the 'finding topics' line if the answer is slow
            var lastEmptyFieldFetch = 0;   // time of the last request for an empty field
            var suggestTimer = null;
            var countTimer = null;
            var suggestSeq = 0;   // used to ignore answers that arrive out of order
            var countSeq = 0;
            var changedEl = document.getElementById('topicChanged');
            var loadedKey = null;   // the selection the results on the page belong to

            function selectionKey() {
                return JSON.stringify(selectedTopics().slice().sort());
            }

            // Show (or hide) the line above the button that says the results on the
            // page are not for the current selection. It repeats the text of the
            // button, so it also shows the number of results. It must be called
            // every time the button text changes.
            function updateChangedMessage() {
                var changed = (selectedTopics().length > 0 && loadedKey !== null
                               && loadedKey !== '[]' && selectionKey() !== loadedKey
                               && !submitEl.disabled);
                if (changed) {
                    changedEl.textContent = 'Selection changed. Click "' + submitEl.value + '" to update.';
                    changedEl.style.display = 'block';
                } else {
                    changedEl.style.display = 'none';
                }
            }
        
            function selectedTopics() {
                var inputs = chipsEl.querySelectorAll('input[name="topic"]');
                return Array.prototype.map.call(inputs, function (el) { return el.value; });
            }
        
            function buildParams(topics) {
                var p = new URLSearchParams();
                p.append('name', TOPIC_NAME);
                topics.forEach(function (t) { p.append('topic', t); });
                return p;
            }
        
            function formatNumber(n) {
                return Number(n).toLocaleString();
            }

            // Turn a response into JSON, but treat an HTTP error as an error.
            function parseJson(r) {
                if (!r.ok) { throw new Error('HTTP ' + r.status); }
                return r.json();
            }
        
            // ---- chips ----------------------------------------------------------
            function addTopic(value) {
                var current = selectedTopics();
                if (current.indexOf(value) !== -1 || current.length >= TOPIC_MAX_SELECTED) { return; }
        
                var chip = document.createElement('span');
                chip.className = 'topic-chip w3-tag w3-round uu-yellow';
        
                var label = document.createElement('span');
                label.textContent = value;
        
                var remove = document.createElement('span');
                remove.className = 'topic-chip-remove';
                remove.setAttribute('role', 'button');
                remove.setAttribute('tabindex', '0');
                remove.setAttribute('aria-label', 'Remove topic ' + value);
                remove.textContent = '\\u00d7';
        
                var hidden = document.createElement('input');
                hidden.type = 'hidden';
                hidden.name = 'topic';
                hidden.value = value;
        
                chip.appendChild(label);
                chip.appendChild(remove);
                chip.appendChild(hidden);
                chipsEl.appendChild(chip);
        
                inputEl.value = '';
                hideSuggestions();
                updateState();
                if (!inputEl.disabled) { inputEl.focus(); }
            }
        
            function removeChip(removeEl) {
                var chip = removeEl.closest('.topic-chip');
                if (chip) {
                    chip.parentNode.removeChild(chip);
                    updateState();
                    if (!inputEl.disabled) { inputEl.focus(); }
                }
            }
        
            chipsEl.addEventListener('click', function (e) {
                if (e.target.classList.contains('topic-chip-remove')) { removeChip(e.target); }
            });
            chipsEl.addEventListener('keydown', function (e) {
                if ((e.key === 'Enter' || e.key === ' ') && e.target.classList.contains('topic-chip-remove')) {
                    e.preventDefault();
                    removeChip(e.target);
                }
            });
        
            // ---- state: counter, input, button ----------------------------------
            function updateState(initialCount) {
                var n = selectedTopics().length;
                var full = n >= TOPIC_MAX_SELECTED;
        
                counterEl.textContent = n + ' of ' + TOPIC_MAX_SELECTED + ' topics selected';
                // readOnly instead of disabled: the field keeps focus, so Backspace can still
                // remove the last chip when the maximum has been reached.
                inputEl.readOnly = full;
                inputEl.classList.toggle('w3-light-grey', full);
                if (full) {
                    inputEl.placeholder = 'Maximum of ' + TOPIC_MAX_SELECTED + ' topics reached. Remove one to add another.';
                } else if (n === 0) {
                    inputEl.placeholder = 'Start typing a topic...';
                } else {
                    inputEl.placeholder = 'Add another topic...';
                }
        
                submitEl.disabled = (n === 0);
                if (n === 0) {
                    submitEl.value = 'Select a topic to search';
                    statusEl.textContent = '';
                    countSeq++;   // invalidate any running count
                    clearTimeout(countTimer);
                } else {
                    submitEl.value = 'Show items';
                    if (initialCount) {
                        // The server already counted this selection when it built
                        // the page, so do not ask again.
                        statusEl.textContent = '';
                        showCount(initialCount);
                    } else {
                        scheduleCount();
                    }
                }
                updateChangedMessage();
            }
        
            // ---- result count on the button -------------------------------------
            function scheduleCount() {
                // Ignore any count that is still on its way for the old selection.
                countSeq++;
                clearTimeout(countTimer);
                statusEl.textContent = 'Counting matching items...';
                // The old number on the button is for the old selection.
                submitEl.value = 'Show items';
                updateChangedMessage();
                countTimer = setTimeout(function () {
                    var topics = selectedTopics();
                    if (topics.length === 0) { return; }
                    var seq = ++countSeq;
                    fetch(COUNT_URL + '?' + buildParams(topics).toString())
                        .then(parseJson)
                        .then(function (d) {
                            if (seq !== countSeq) { return; }
                            showCount(d);
                        })
                        .catch(function () {
                            if (seq !== countSeq) { return; }
                            statusEl.textContent = 'The number of items could not be determined. You can still search.';
                            submitEl.value = 'Show items';
                            updateChangedMessage();
                        });
                }, 300);
            }
        
            function showCount(d) {
                showCountOnButton(d);
                updateChangedMessage();
            }

            function showCountOnButton(d) {
                if (d.count === null) {
                    statusEl.textContent = 'The number of items could not be determined. You can still search.';
                    submitEl.value = 'Show items';
                    return;
                }
                if (d.capped) {
                    submitEl.value = 'Show ' + formatNumber(TOPIC_COUNT_CAP) + '+ items';
                    statusEl.textContent = 'More than ' + formatNumber(TOPIC_COUNT_CAP) + ' items. Add another topic to narrow down.';
                    return;
                }
                if (d.count === 0) {
                    submitEl.value = 'No items';
                    submitEl.disabled = true;
                    statusEl.textContent = 'No item has all these topics. Remove a topic to widen the search.';
                    return;
                }
                submitEl.value = 'Show ' + formatNumber(d.count) + (d.count === 1 ? ' item' : ' items');
                statusEl.textContent = '';
            }
        
            // ---- suggestions ----------------------------------------------------
            function highlighted(text, start, length) {
                var span = document.createElement('span');
                if (typeof start !== 'number' || start < 0) {
                    span.textContent = text;
                    return span;
                }
                span.appendChild(document.createTextNode(text.substring(0, start)));
                var b = document.createElement('b');
                b.textContent = text.substring(start, start + length);
                span.appendChild(b);
                span.appendChild(document.createTextNode(text.substring(start + length)));
                return span;
            }
        
            function hideSuggestions() {
                // Also cancel a pending or running suggestion request. Without this, the
                // dropdown can reappear after a topic was picked.
                clearTimeout(suggestTimer);
                clearTimeout(loadingTimer);
                suggestSeq++;
                suggestionsFor = '';
                boxEl.style.display = 'none';
                boxEl.innerHTML = '';
                suggestions = [];
                activeIndex = -1;
                inputEl.setAttribute('aria-expanded', 'false');
                inputEl.removeAttribute('aria-activedescendant');
            }
        
            function setActive(i, fromMouse) {
                var rows = boxEl.querySelectorAll('.topic-option');
                if (rows.length === 0) { return; }
                if (activeIndex >= 0 && rows[activeIndex]) {
                    rows[activeIndex].classList.remove('uu-yellow');
                    rows[activeIndex].setAttribute('aria-selected', 'false');
                }
                // Stop at the first and the last row, do not wrap around.
                activeIndex = Math.max(0, Math.min(i, rows.length - 1));
                rows[activeIndex].classList.add('uu-yellow');
                rows[activeIndex].setAttribute('aria-selected', 'true');
                inputEl.setAttribute('aria-activedescendant', rows[activeIndex].id);
                if (!fromMouse) {
                    if (activeIndex === 0) {
                        // First row: scroll to the very top, so a group heading above it is visible too.
                        boxEl.scrollTop = 0;
                    } else if (activeIndex === rows.length - 1) {
                        // Last row: scroll to the very end of the dropdown, so the
                        // line below the options ("+ N more, keep typing...") is visible too.
                        boxEl.scrollTop = boxEl.scrollHeight;
                    } else {
                        rows[activeIndex].scrollIntoView({block: 'nearest'});
                    }
                }
            }
        
            function renderSuggestions(data, q) {
                boxEl.innerHTML = '';
                // Only the options are in the listbox. The messages below it are not
                // options and would be wrong inside a role=listbox element.
                var listEl = document.createElement('div');
                listEl.id = 'topicOptions';
                listEl.setAttribute('role', 'listbox');
                boxEl.appendChild(listEl);
                inputEl.setAttribute('aria-controls', 'topicOptions');
                inputEl.removeAttribute('aria-activedescendant');
                suggestions = data.items.map(function (x) { return x.value; });
                suggestionsFor = q;
                activeIndex = -1;
        
                if (data.items.length === 0) {
                    var none = document.createElement('div');
                    none.className = 'w3-padding w3-text-grey';
                    none.setAttribute('role', 'status');
                    if (data.narrowed && q === '') {
                        none.textContent = 'No other topics occur together with your selection.';
                    } else if (data.narrowed) {
                        none.textContent = 'No topic that occurs together with your selection matches "' + q
                                           + '". Check the spelling or try a shorter term.';
                    } else {
                        none.textContent = 'No topics match "' + q + '". Check the spelling or try a shorter term.';
                    }
                    boxEl.appendChild(none);
                }
        
                // The matches are in 3 groups, the most likely matches first (see
                // _search_topics()). Each group gets a heading. The headings are not
                // options, so setActive() and the arrow keys skip them. With an empty
                // field there are no groups (group is null), so no headings.
                var groupTitles = [
                    'Starts with "' + q + '"',
                    'A word starts with "' + q + '"',
                    'Contains "' + q + '" (less likely matches)'
                ];
                var lastGroup = null;

                data.items.forEach(function (item, i) {
                    if (item.group !== null && item.group !== undefined && item.group !== lastGroup) {
                        var heading = document.createElement('div');
                        heading.className = 'topic-group w3-small w3-text-grey';
                        heading.setAttribute('role', 'presentation');
                        heading.textContent = groupTitles[item.group];
                        listEl.appendChild(heading);
                        lastGroup = item.group;
                    }

                    var row = document.createElement('div');
                    row.className = 'topic-option';
                    row.setAttribute('role', 'option');
                    row.id = 'topicOption' + i;
                    row.setAttribute('aria-selected', 'false');
        
                    // item.match: where the typed text starts, calculated by the server.
                    row.appendChild(highlighted(item.value, item.match, q.length));
        
                    var count = document.createElement('span');
                    count.className = 'w3-small w3-text-grey topic-option-count';
                    // If the list is narrowed to the topics that occur together with the
                    // selected topics, the number is the number of items that
                    // have this topic and all selected topics (see _find_related_topics()).
                    // For a very broad selection it was counted in a sample: show a ~.
                    if (data.narrowed && data.approximate) {
                        count.title = 'Approximate: counted in a sample of the items of your selection';
                    } else if (data.narrowed) {
                        count.title = 'Number of items with this topic and all selected topics';
                    } else {
                        count.title = 'Number of items linked to this topic';
                    }
                    count.textContent = (data.narrowed && data.approximate ? '~' : '') + formatNumber(item.degree);
                    row.appendChild(count);
        
                    // mousedown (not click) so the input keeps focus.
                    row.addEventListener('mousedown', function (e) {
                        e.preventDefault();
                        addTopic(item.value);
                    });
                    // mousemove instead of mouseenter: mouseenter also fires when the rows scroll
                    // under a mouse that does not move, which would steal the highlight
                    // from the keyboard.
                    row.addEventListener('mousemove', function (e) {
                        if (e.movementX === 0 && e.movementY === 0) { return; }
                        if (i !== activeIndex) { setActive(i, true); }
                    });
                    listEl.appendChild(row);
                });
        
                if (data.total > data.items.length) {
                    var more = document.createElement('div');
                    more.className = 'w3-small w3-text-grey w3-border-top topic-more';
                    more.textContent = '+ ' + formatNumber(data.total - data.items.length) + ' more, keep typing to narrow down';
                    boxEl.appendChild(more);
                }

                if (data.narrowed && data.approximate) {
                    var note = document.createElement('div');
                    note.className = 'w3-small w3-text-grey w3-border-top topic-more';
                    note.textContent = 'Very broad selection: the numbers (~) are approximate and rare topics may be missing.';
                    boxEl.appendChild(note);
                }
        
                boxEl.style.display = 'block';
                inputEl.setAttribute('aria-expanded', 'true');
            }
        
            // Shown while the answer of the server is slow.
            function showLoading() {
                boxEl.innerHTML = '';
                var wait = document.createElement('div');
                wait.className = 'w3-padding w3-text-grey';
                wait.setAttribute('role', 'status');
                wait.textContent = 'Finding topics that go with your selection...';
                boxEl.appendChild(wait);
                boxEl.style.display = 'block';
                inputEl.setAttribute('aria-expanded', 'true');
            }

            function fetchSuggestions(q) {
                var seq = ++suggestSeq;
                var params = buildParams(selectedTopics());
                params.append('q', q);
                // With topics selected, the first request for a selection can take a
                // moment (the server asks the database which topics occur together
                // with them). If the answer is not there after 250 ms, say so.
                clearTimeout(loadingTimer);
                if (selectedTopics().length > 0) {
                    loadingTimer = setTimeout(function () {
                        if (seq === suggestSeq) { showLoading(); }
                    }, 250);
                }
                fetch(SUGGEST_URL + '?' + params.toString())
                    .then(parseJson)
                    .then(function (d) {
                        if (seq !== suggestSeq) { return; }
                        clearTimeout(loadingTimer);
                        renderSuggestions(d, q);
                    })
                    .catch(function () { if (seq === suggestSeq) { hideSuggestions(); } });
            }
        
            // Show the first topics alphabetically (or, when topics are selected, the
            // first related topics alphabetically) when the user clicks in an empty field.
            function showTopicsForEmptyField() {
                if (inputEl.readOnly || inputEl.value.trim() !== '') { return; }
                if (boxEl.style.display === 'block') { return; }
                // Clicking in the field fires focus and click within a few
                // milliseconds. Ask the server only once.
                if (Date.now() - lastEmptyFieldFetch < 300) { return; }
                lastEmptyFieldFetch = Date.now();
                fetchSuggestions('');
            }

            inputEl.addEventListener('focus', showTopicsForEmptyField);
            // Also on click, because the field can already have the focus
            // (the dropdown was closed with Escape or after picking a topic).
            inputEl.addEventListener('click', showTopicsForEmptyField);

            inputEl.addEventListener('input', function () {
                // Ignore any answer that is still on its way for older text.
                suggestSeq++;
                clearTimeout(suggestTimer);
                var q = inputEl.value.trim();
                if (q.length === 0) {
                    // The user deleted the text: show the first topics again.
                    suggestTimer = setTimeout(function () { fetchSuggestions(''); }, 200);
                    return;
                }
                if (q.length < MIN_CHARS) {
                    suggestSeq++;
                    hideSuggestions();
                    return;
                }
                suggestTimer = setTimeout(function () { fetchSuggestions(q); }, 200);
            });
        
            inputEl.addEventListener('keydown', function (e) {
                if (e.key === 'ArrowDown') {
                    e.preventDefault();
                    e.stopPropagation();
                    if (boxEl.style.display !== 'block') {
                        // Dropdown was closed (for example with Escape): open it again.
                        showTopicsForEmptyField();
                        return;
                    }
                    setActive(activeIndex + 1);
                } else if (e.key === 'ArrowUp') {
                    e.preventDefault();
                    e.stopPropagation();
                    // With nothing highlighted (-1), select the last row.
                    // Otherwise go up, setActive() stops at the first row.
                    if (activeIndex < 0) {
                        setActive(boxEl.querySelectorAll('.topic-option').length - 1);
                    } else {
                        setActive(activeIndex - 1);
                    }
                } else if (e.key === 'Escape') {
                    hideSuggestions();
                } else if (e.key === 'Backspace' && inputEl.value === '') {
                    // Like in most chip inputs: Backspace in an empty field removes the last chip.
                    var removeButtons = chipsEl.querySelectorAll('.topic-chip-remove');
                    if (removeButtons.length > 0) { removeChip(removeButtons[removeButtons.length - 1]); }
                } else if (e.key === 'Enter') {
                    // Enter in a text field would submit the form. While the user is
                    // typing a topic, it should pick a topic instead.
                    var typed = inputEl.value.trim();
                    if (typed === '' && boxEl.style.display === 'block'
                            && activeIndex >= 0 && suggestions[activeIndex] !== undefined) {
                        // Empty field, dropdown open and a row highlighted with the arrow
                        // keys: Enter picks it. Without a highlighted row, Enter still
                        // submits the form.
                        e.preventDefault();
                        addTopic(suggestions[activeIndex]);
                        return;
                    }
                    if (typed !== '') {
                        e.preventDefault();
                        if (typed.length < MIN_CHARS) {
                            return;   // too short for suggestions
                        }
                        if (typed !== suggestionsFor) {
                            // The list on screen (if any) belongs to older text, so do not
                            // pick from it. Fetch suggestions for the current text
                            // now instead of waiting for the timer.
                            clearTimeout(suggestTimer);
                            fetchSuggestions(typed);
                        } else if (activeIndex >= 0 && suggestions[activeIndex] !== undefined) {
                            addTopic(suggestions[activeIndex]);
                        } else if (suggestions.length > 0) {
                            addTopic(suggestions[0]);
                        }
                    }
                }
            });
        
            // Close the dropdown when the field loses focus, for example with Tab.
            inputEl.addEventListener('blur', function () { hideSuggestions(); });
            // A mousedown in the dropdown (for example on its scrollbar) must not take
            // the focus from the field, otherwise the blur above would close it.
            boxEl.addEventListener('mousedown', function (e) { e.preventDefault(); });

            document.addEventListener('click', function (e) {
                if (!wrapperEl.contains(e.target)) { hideSuggestions(); }
            });
        
            // The server may have put the result count for the selection in the URL
            // in the form, see _get_topic_selector_html().
            var formEl = document.getElementById('topicForm');
            var initialCount = null;
            if (formEl.hasAttribute('data-initial-count')) {
                initialCount = {
                    count: parseInt(formEl.getAttribute('data-initial-count'), 10),
                    capped: formEl.getAttribute('data-initial-capped') === '1'
                };
            }
            loadedKey = selectionKey();
            updateState(initialCount);
        })();
        </script>
        '''
    html = (javascript.replace('__MAX_TOPICS__', max_topics)
                      .replace('__MIN_CHARS__', min_chars)
                      .replace('__COUNT_CAP__', count_cap))
    return html


# Should be moved to ricgraph_explorer_constants.py.
def get_topics_selector_css() -> str:
    """Return the <style> block for the topic selector.

    The chips and the dropdown rows are created in two places: on the server
    (Python, for topics that are already selected) and in the browser
    (JavaScript, for topics the user adds). Both only set CSS classes. The
    layout is defined here, so there is one place to change it.

    Note that this is not an f\"\"\" string, so braces do not need to be doubled.

    :return: HTML with the CSS for the selector.
    """
    css = '''
        <style>
        .topic-chips { margin-bottom: 4px; }
        .topic-chip { display:inline-block; margin:0 6px 6px 0; padding:4px 10px; font-size:14px; }
        .topic-chip-remove { cursor:pointer; font-weight:bold; margin-left:8px; }
        .topic-counter { margin-bottom:8px; }
        .topic-search-wrapper { position:relative; width:''' + field_button_width + '''; max-width:100%;}
        .topic-suggestions { max-height:360px; overflow-y:auto; }
        .topic-option { display:flex; justify-content:space-between; gap:12px;
                        padding:6px 12px; cursor:pointer; }
        .topic-option-count { white-space:nowrap; }
        .topic-group { padding:4px 12px; background-color:#f1f1f1; }
        .topic-more { padding:6px 12px; }
        .topic-status { min-height:1.5em; margin-top:8px; }
        </style>
        '''
    return css


# Should stay in this file.
def _make_cache_key(prefix: str, topic_name: str, selected_topics: List[str]) -> str:
    """Make the key to be used in the Ricgraph cache for a selection of topics.

    The selected topics cannot be used directly in a key: a Memcached key
    can be at most 250 bytes and cannot contain spaces or control characters,
    and 10 topics can easily be longer than that. So the kind of topic and the
    sorted selected topics are hashed. The order in which the topics were
    selected does not matter.

    :param prefix: one of the TOPIC_CACHE_PREFIX_* constants.
    :param topic_name: the kind of topic, for example 'TOPIC' or 'SDG'.
    :param selected_topics: topic values.
    :return: the key.
    """
    raw = json.dumps([topic_name, sorted(selected_topics)], ensure_ascii=False)
    # We hash the kind of topic and the sorted topic list with SHA-256.
    # An SHA-256 hex digest is always 64 characters, whatever the input.
    return prefix + hashlib.sha256(raw.encode('utf-8')).hexdigest()


# Should stay in this file.
def _ensure_topics_loaded(topic_name: str) -> None:
    """Load the topics of one kind and their degrees into memory, if that has not been done yet.

    The database is static, so this is done only once per process and per kind
    of topic (with several Gunicorn workers: once per worker, which is intended,
    see the comment at _topics). It fills the module
    level variables _topics and _degree_by_value for this kind of topic, see
    load_topics_degrees(). If no topics could be loaded they stay empty, and the
    next call tries again.

    :param topic_name: the kind of topic, for example 'TOPIC' or 'SDG'.
    :return: None.
    """
    global _topics, _degree_by_value

    if len(_topics.get(topic_name, [])) == 0:
        _topics[topic_name], _degree_by_value[topic_name] = load_topics_degrees(topic_name)
    return


# Should stay in this file.
def _get_selected_topics_from_request() -> List[str]:
    """Parse topic selections from request arguments.

    The UI uses repeated GET parameters:
        ?topic=Topic+1&topic=Topic+2...

    :return: list of selected topic strings (unique, max TOPIC_MAX_SELECTED)
    """
    selected = get_url_parameter_list('topic', use_escape=False)
    cleaned = []
    for t in selected:
        if t is None:
            continue
        t = str(t).strip()
        if t == '':
            continue
        if t not in cleaned:
            cleaned.append(t)

    return cleaned[:TOPIC_MAX_SELECTED]


# Should stay in this file.
def _search_topics(topic_name: str,
                   query_text: str,
                   excluded: List[str],
                   max_nr_items: int = TOPIC_MAX_SUGGESTIONS,
                   allowed: Optional[Dict[str, int]] = None) -> Tuple[List[dict], int]:
    """Find topics matching what the user typed, using the in-memory cache.

    The matches are put in 3 groups, the most likely matches first:
      0. topic starts with the typed text. This is usually what you mean when
         you type the beginning of a word, for example 'ae'.
      1. a word in the topic starts with the typed text, for example
         'Neonatal aeration' for 'ae'.
      2. topic contains the typed text anywhere. This is often just noise,
         such as 'Mediaeval' or a part of a longer word.
    The group number is returned as 'group', the browser shows a heading for
    each group.

    Only max_nr_items topics are returned, so it matters which ones. They are
    chosen in two steps:
      a. Selection: sort on group, then on degree (most used first), and take
         the first max_nr_items. This makes sure that the most likely and the
         most used topics are not pushed out by less useful ones. There are
         ~3000 topics, so a short text can match hundreds of them.
      b. Display: sort the selected topics on group, then alphabetically. This
         is easier to scan than an order on degree, which looks random.
    The number shown on the right of each topic is the degree (or the number of
    shared neighbors, see 'allowed'), so the user can still see the popularity.

    :param topic_name: the kind of topic, for example 'TOPIC' or 'SDG'. Only topics of this kind are suggested.
    :param query_text: the text the user typed. If empty, the topics with the
        first topics alphabetically are returned (shown when the user clicks in
        the field).
    :param excluded: topics that are already selected, not suggested again.
    :param max_nr_items: maximum number of suggestions to return.
    :param allowed: if not None, only topics in this dict are suggested. These
        are the topics related to the selected topics, see
        _find_related_topics(). Its values (number of neighbors shared with the
        selection) are then used instead of the degree, for ranking and for the
        number in the dropdown. If None, all topics are suggested.
    :return: tuple (suggestions, total_nr_matches). suggestions is a list of
        dicts {'value', 'degree', 'match', 'group'}. 'match' is the position in
        'value' where the typed text starts, so the browser can show that
        part in bold (for a group 1 match this is the start of the word).
        'group' is 0, 1 or 2 (see above), or None if the text is empty.
    """
    q = query_text.strip().lower()
    # An empty text is allowed: the user clicked in the field and gets the first
    # topics alphabetically ("browse mode"). Every topic then matches at
    # position 0, and the sort below is on the lowercase value only.
    # Text that is non-empty but too short gives no suggestions.
    if 0 < len(q) < TOPIC_MIN_CHARS_FOR_SUGGESTIONS:
        return [], 0

    excluded_set = set(excluded)
    word_start = re.compile(r'(?:^|[\s\-/(\[,;:])' + re.escape(q))

    ranked = []
    for topic in _topics.get(topic_name, []):
        if topic['value'] in excluded_set:
            continue
        if allowed is not None and topic['value'] not in allowed:
            continue
        degree = allowed[topic['value']] if allowed is not None else topic['degree']
        lower = topic['value_lc']
        if lower.startswith(q):
            rank = 0
            position = 0
        else:
            word_match = word_start.search(lower)
            if word_match:
                rank = 1
                # The match includes the character before the word, skip it.
                position = word_match.end() - len(q)
            else:
                position = lower.find(q)
                if position < 0:
                    continue
                rank = 2
        ranked.append((rank, -degree, lower, topic, position, degree))

    if q == '':
        # Browse mode (empty field): alphabetical, which looks familiar.
        # There are no groups, every topic matches.
        ranked.sort(key=lambda x: x[2])
        selected = ranked[:max_nr_items]
        group_of = lambda r: None
    else:
        # a. Selection: which max_nr_items topics are shown. Best group first,
        #    then the most used topic first, then alphabetical (ties).
        ranked.sort(key=lambda x: (x[0], x[1], x[2]))
        selected = ranked[:max_nr_items]
        # b. Display: in what order. Within a group alphabetical.
        selected.sort(key=lambda x: (x[0], x[2]))
        group_of = lambda r: r[0]
    suggestions = [{'value': r[3]['value'], 'degree': r[5], 'match': r[4], 'group': group_of(r)}
                   for r in selected]
    return suggestions, len(ranked)


# Should stay in this file.
def _get_initial_count(nr_found: int, truncated: bool) -> Optional[Tuple[int, bool]]:
    """Derive the number for the search button from the result query of the page.

    When the page is loaded with topics already selected, the result query has
    just run (with a LIMIT of max_nr_items + 1, or no LIMIT if max_nr_items is 0,
    see _find_neighbors_for_topics()).
    Often that tells us the count, so the browser does not need to ask
    /topicspage/count (which would run a second query for the same selection).

    :param nr_found: number of neighbors returned by the result query.
    :param truncated: True if the result query found more than it returned.
    :return: tuple (count, capped) as used by /topicspage/count, or None if
        the result query cannot tell (the browser then asks the server).
    """
    at_least = nr_found + (1 if truncated else 0)
    if at_least > TOPIC_COUNT_CAP:
        return TOPIC_COUNT_CAP, True
    if not truncated:
        return nr_found, False
    return None


# Should stay in this file.
def _get_topic_selector_html(topic_name: str,
                             selected_topics: List[str],
                             extra_params: Dict[str, str],
                             initial_count: Optional[Tuple[int, bool]] = None) -> str:
    """Create HTML for the type-ahead topic selector with chips.

    The selected topics are rendered as chips on the server (so a
    bookmarked URL shows them), and the JavaScript adds/removes chips
    afterward. Each chip holds a hidden <input name="topic">, so the normal
    GET form submit produces ?topic=A&topic=B...

    :param topic_name: the kind of topic, for example 'TOPIC' or 'SDG'. It is shown to the user.
    :param selected_topics: currently selected topic values.
    :param extra_params: other URL parameters to keep when the form is
        submitted (for example discoverer_mode).
    :param initial_count: tuple (count, capped) if the number of items of the
        selected topics is already known, see _get_initial_count().
        It is passed to the JavaScript in data-attributes of the form.
    :return: HTML string.
    """
    html = get_html_for_cardstart()
    html += get_topics_selector_css()
    html += '<h2>Find items by ' + topic_name + '</h2>'
    html += '<p>Search for topics of the kind <b>' + topic_name
    html += '</b> harvested into Ricgraph and select up to '
    html += str(TOPIC_MAX_SELECTED) + ' of them. '
    html += 'Ricgraph Explorer will show all items that match <em>all</em> '
    html += 'selected topics.</p>'

    html += '<p>Click in the field below to see topics, or type at least '
    html += str(TOPIC_MIN_CHARS_FOR_SUGGESTIONS) + ' characters. '
    html += 'The suggestions are in 3 groups, the most likely matches first: '
    html += '(1) topics that start with what you typed, '
    html += '(2) topics with a word that starts with it, and '
    html += '(3) topics that contain it anywhere. '
    html += 'Within a group the topics are sorted alphabetically. '
    html += 'When there are more matches than shown, '
    html += 'the most used topics are shown. '
    html += 'The number on the right is the number of items linked to a topic. '
    html += 'After you have selected a topic, only topics that occur together '
    html += 'with your selection are suggested, '
    html += 'and the number is how many items have that topic and all selected topics '
    html += '(marked with "~" if it was counted in a sample, which happens '
    html += 'for a very broad selection).</p>'

    html += '<p><b>Limits.</b> '
    html += 'You can select up to ' + str(TOPIC_MAX_SELECTED) + ' topics. '
    html += 'The dropdown shows at most ' + str(TOPIC_MAX_SUGGESTIONS)
    html += ' topics at a time. '
    html += 'The number on the button counts up to ' + format(TOPIC_COUNT_CAP, ',')
    html += ' items ("' + format(TOPIC_COUNT_CAP, ',') + '+" means more). '
    html += 'For a very broad selection (more than '
    html += format(TOPIC_RELATED_MAX_NEIGHBORS, ',') + ' items) the numbers '
    html += 'in the dropdown are estimated from a sample and marked with "~".</p>'

    html += '<noscript><p class="w3-text-red">JavaScript is needed to search '
    html += 'for and add topics. Topics that are already selected can '
    html += 'still be searched.</p></noscript>'

    form_attributes = ' data-topic-name="' + topic_name + '"'
    if initial_count is not None:
        form_attributes += (' data-initial-count="' + str(int(initial_count[0])) + '"'
                           + ' data-initial-capped="' + ('1' if initial_count[1] else '0') + '"')
    html += ('<form method="get" action="/topicspage/" id="topicForm" autocomplete="off"'
             + form_attributes + '>')

    for key, val in extra_params.items():
        html += ('<input type="hidden" name="' + key + '" value="'
                 + val + '">')

    # Chips with the selected topics (and the counter).
    html += '<div id="topicChips" class="topic-chips">'
    for t in selected_topics:
        val_escaped = html_lib.escape(str(t), quote=True)
        html += '<span class="topic-chip w3-tag w3-round uu-yellow">'
        html += '<span>' + val_escaped + '</span>'
        html += ('<span class="topic-chip-remove" role="button" tabindex="0" '
                 'aria-label="Remove topic ' + val_escaped + '">&times;</span>')
        html += '<input type="hidden" name="topic" value="' + val_escaped + '">'
        html += '</span>'
    html += '</div>'
    html += '<div id="topicCounter" class="w3-small w3-text-grey topic-counter"></div>'

    # Search field with suggestion dropdown.
    html += '<div id="topicSearchWrapper" class="topic-search-wrapper">'
    html += ('<input class="w3-input w3-border w3-padding" type="text" id="topicSearchInput" '
             'placeholder="Start typing a topic..." role="combobox" aria-autocomplete="list" '
             'aria-controls="topicSuggestions" aria-expanded="false">')
    # The JavaScript puts the options in a role="listbox" element inside this div.
    html += ('<div id="topicSuggestions" class="w3-white w3-border w3-card topic-suggestions" '
             'style="display: none;"></div>')
    html += '</div>'

    html += '<div id="topicStatus" class="w3-small w3-text-grey topic-status" aria-live="polite"></div>'
    html += ('<div id="topicChanged" style="display: none;">'
             'Selection changed. Click Show items to update.</div>')

    html += '<br/>'
    html += '<input id="topicSubmit" class="' + button_style + '"' + button_width
    html += 'type=submit value="Show items"/>'
    html += '</form>'

    html += get_topics_selector_javascript(max_topics=str(TOPIC_MAX_SELECTED),
                                           min_chars=str(TOPIC_MIN_CHARS_FOR_SUGGESTIONS),
                                           count_cap=str(TOPIC_COUNT_CAP))
    html += get_html_for_cardend()
    return html


# ########################################################################
# JSON endpoints used by the type-ahead UI from JavaScript.
# ########################################################################

# Should stay in this file.
@_topicspage_bp.route(rule='/topicspage/suggest', methods=['GET'])
def topicspage_suggest() -> Response:
    """Return topic suggestions for what the user typed, as JSON.

    It is called from JavaScript by get_topics_selector_javascript().
    We need it because Python functions run on the server and this dropdown
    runs in the user's browser, so after the page has loaded the browser
    can only reach Python over HTTP. The endpoint is just that HTTP adapter.
    The browser can make a request to a URL in the background and get the
    answer back without leaving the page. This is what fetch() does
    in the JavaScript.

    Request: /topicspage/suggest?name=TOPIC&q=clim&topic=<already selected>&topic=...
    (name is the kind of topic. An unknown name gives HTTP status 400.)
    Response: {"items": [{"value": "...", "degree": 123, "match": 0, "group": 0}, ...],
               "total": 87, "narrowed": false, "approximate": false}
    ("match" is where the typed text starts in "value", to show it in bold.
    "group" is 0, 1 or 2, or null for an empty q, see _search_topics().
    "narrowed" is true if only topics that occur together with the selected
    topics are suggested, see _find_related_topics(). "approximate" is true if
    the numbers of such a narrowed list were counted in a sample, because the
    selection is very broad.)
    The answer may be cached by the browser for TOPIC_SUGGEST_BROWSER_CACHE_SECONDS.

    Without selected topics this only uses the in-memory topic cache. With
    selected topics, the first request for a selection runs one database query
    (with a timeout), after that the answer comes from a cache. So it is safe
    to call on every keystroke (the browser does debounce anyway).
    """
    query_params = get_url_query_params()
    topic_name = query_params['name']
    if topic_name == '':
        response = jsonify(error='Unknown value for the URL parameter name.')
        response.status_code = 400
        return response
    _ensure_topics_loaded(topic_name)

    query_text = request.args.get('q', default='')
    excluded = _get_selected_topics_from_request()
    # With no topics selected, allowed is None, and all topics are suggested.
    # It is also None if the related topics query failed or timed out.
    allowed = None
    approximate = False
    if len(excluded) > 0:
        related = _find_related_topics(topic_name, excluded)
        if related is not None:
            allowed, approximate = related
    items, total = _search_topics(topic_name=topic_name, query_text=query_text, excluded=excluded,
                                  allowed=allowed)
    response = jsonify(items=items, total=total, narrowed=allowed is not None,
                       approximate=approximate)
    response.headers['Cache-Control'] = 'private, max-age=' + str(TOPIC_SUGGEST_BROWSER_CACHE_SECONDS)
    return response


# Should stay in this file.
@_topicspage_bp.route(rule='/topicspage/count', methods=['GET'])
def topicspage_count() -> Response:
    """Return the (capped) number of neighbors matching ALL selected topics.
    Also see explanation in def topicspage_suggest()

    Request: /topicspage/count?name=TOPIC&topic=A&topic=B
    Response: {"count": 42, "capped": false}
              {"count": 1000, "capped": true}     (more than TOPIC_COUNT_CAP)
              {"count": null, "capped": false}    (failed or timed out)

    :return: JSON response as described above.
    """
    query_params = get_url_query_params()
    topic_name = query_params['name']
    if topic_name == '':
        response = jsonify(error='Unknown value for the URL parameter name.')
        response.status_code = 400
        return response
    _ensure_topics_loaded(topic_name)

    selected_topics = _get_selected_topics_from_request()
    nr = _count_neighbors_for_topics(topic_name, selected_topics)
    if nr is None:
        return jsonify(count=None, capped=False)
    return jsonify(count=min(nr, TOPIC_COUNT_CAP), capped=nr > TOPIC_COUNT_CAP)


# ########################################################################
# The page
# ########################################################################

# Should stay in this file.
@_topicspage_bp.route(rule='/topicspage/', methods=['GET'])
def topicspage() -> str:
    """Ricgraph Explorer Topics page.

    Page behavior:
      - Always show the type-ahead selector (with the selected topics as chips).
      - If no topics are selected: stop there.
      - If topics are selected:
          1) find neighbors that match ALL topics (AND), at most max_nr_items
          2) show neighbors
          3) find and show person-root nodes connected to those neighbors

    :return: HTML to be rendered.
    """
    page_footer = get_page_footer()
    html = html_body_start

    page_params = get_url_page_params()
    query_params = get_url_query_params()

    max_nr_items = query_params['max_nr_items']
    max_nr_table_rows = page_params['max_nr_table_rows']
    discoverer_mode = page_params['discoverer_mode']
    if discoverer_mode == DISCOVERER_MODE_DETAILS:
        table_columns = TABLE_DETAIL_COLUMNS
        html += get_you_searched_for_card(page_params=page_params,
                                          query_params=query_params)
    else:
        table_columns = TABLE_RESEARCH_OUTPUT_COLUMNS

    # Keep these URL parameters when the form is submitted.
    extra_params: Dict[str, str] = {}
    if discoverer_mode != '':
        extra_params['discoverer_mode'] = discoverer_mode
    if 'max_nr_items' in request.args:
        extra_params['max_nr_items'] = str(max_nr_items)
    if 'max_nr_table_rows' in request.args:
        extra_params['max_nr_table_rows'] = str(max_nr_table_rows)

    topic_name = query_params['name']
    if topic_name == '':
        html += get_page_title(title='Topics')
        html += get_message(message='No topics found, a "name" URL parameter is needed.',
                            please_try_again=False)
        html += page_footer + html_body_end
        return html

    html += get_page_title(title='Topics (' + topic_name + ')')
    extra_params['name'] = topic_name
    _ensure_topics_loaded(topic_name)

    # The topics themselves are not sent to the browser. We only need to know
    # that there are some (this also warms up the cache).
    if len(_topics.get(topic_name, [])) == 0:
        html += get_message(message='No topics with name ' + topic_name + ' were found in Ricgraph.',
                            please_try_again=False)
        html += page_footer + html_body_end
        return html

    # Find the neighbors before the selector is drawn: the result of this query
    # also tells the selector the number for the search button, so the browser
    # does not have to ask for it with a second query.
    neighbor_nodes: List[Node] = []
    initial_count: Optional[Tuple[int, bool]] = None
    selected_topics = _get_selected_topics_from_request()

    if len(selected_topics) > 0:
        # We never get here on the first call to this page, only when something
        # has been selected (which will only happen on a second or later call to
        # this page).
        neighbor_nodes, truncated = _find_neighbors_for_topics(topic_name=topic_name,
                                                               selected_topics=selected_topics,
                                                               max_nr_items=max_nr_items)
        initial_count = _get_initial_count(nr_found=len(neighbor_nodes),
                                           truncated=truncated)

    html += _get_topic_selector_html(topic_name=topic_name,
                                     selected_topics=selected_topics,
                                     extra_params=extra_params,
                                     initial_count=initial_count)

    if len(selected_topics) == 0:
        html += get_message(message='Select a topic to see items.',
                            please_try_again=False)
        html += page_footer + html_body_end
        return html
    if len(neighbor_nodes) == 0:
        html += get_message(message='Ricgraph Explorer could not find any items '
                                    + 'that match all selected topics.')
        html += page_footer + html_body_end
        return html

    html += get_regular_table(nodes_list=neighbor_nodes,
                              page_params=page_params,
                              query_params=query_params,
                              table_header='Items matching all selected topics:',
                              table_columns=table_columns)

    personroot_nodes = _find_personroots_for_neighbors(neighbor_nodes=neighbor_nodes,
                                                       max_nr_items=max_nr_items)
    if len(personroot_nodes) == 0:
        html += get_message(message='Ricgraph Explorer could not find any person-root nodes '
                                    + 'connected to these items.',
                            please_try_again=False)
        html += page_footer + html_body_end
        return html

    html += get_regular_table(nodes_list=personroot_nodes,
                              page_params=page_params,
                              query_params=query_params,
                              table_header='Person-root nodes connected to these items:',
                              table_columns=table_columns)

    html += page_footer + html_body_end
    return html
