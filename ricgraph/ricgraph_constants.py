# ########################################################################
#
# Ricgraph - Research in context graph
#
# ########################################################################
#
# MIT License
#
# Copyright (c) 2023 - 2026 Rik D.T. Janssen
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
# Ricgraph constants.
# For more information about Ricgraph and Ricgraph Explorer,
# go to https://www.ricgraph.eu and https://docs.ricgraph.eu.
#
# ########################################################################
#
# Original version Rik D.T. Janssen, December 2022.
# Updated Rik D.T. Janssen, February, March, September to December 2023.
# Updated Rik D.T. Janssen, February to June, September to December  2024.
# Updated Rik D.T. Janssen, January to June 2025, March 2026.
#
# ########################################################################

from typing import TypedDict
from re import escape, compile, IGNORECASE


# A TypedDict helps to describe the exact keys and value types a dictionary
# is supposed to have. The type definition shows which fields are
# required, optional, or read‑only.
# It also prevents adding a function parameter when a new parameter
# is necessary for e.g. a Cypher query.
# This TypedDict is filled in ricgraph_utils.py/create_empty_query_params(),
# and in ricgraph_explorer_utils.py/get_url_query_params().
# If you add something, add it there too.
class QueryParams(TypedDict):
    key: str
    name: str
    name_list: list[str]
    category: str
    category_list: list[str]
    value: str
    year_first: str
    year_last: str
    license: list[str]
    access: list[str]
    source_system: str
    source_system2: str
    start_orgs: str
    collab_orgs: str
    max_nr_items: int
    skip_nr_nodes: int


# This TypedDict is filled in ricgraph_utils.py/create_empty_page_params(),
# and in ricgraph_explorer_utils.py/get_url_page_params().
# If you add something, add it there too.
class PageParams(TypedDict):
    collab_mode: str
    discoverer_mode: str
    histogram_mode: str
    max_nr_table_rows: int
    origin: str
    overlap_mode: str
    search_mode: str
    view_mode: str


# This TypedDict is a buffer/cache for the elements retrieved
# from the graph database. Since retrieving elements may be
# expensive, we get a batch_size of them and then return them
# in pages of page_size. This is useful for the e.g. REST API.
# graph_function_name is the function we call, and it has
# graph_function_kwargs as parameters.
# first_element and last_element are the 'real' indexes of
# elements. E.g., if elements has a length of 100, and first_element
# is 200, then the first element of elements is the 200-th element
# returned from graph_function_name.
# If exhausted is True, there are no more elements to retrieve
# from graph_function_name, so it is not necessary to recall it.
class GraphResultCache(TypedDict):
    first_element: int      # Counts from 0, not from 1.
    last_element: int       # So with 10 elems this will be 9.
    elements: list[dict]    # In the dict, the elements are 0..9.
    exhausted: bool
    page_size: int
    batch_size: int
    graph_function_name: str
    graph_function_kwargs: dict


RICGRAPH_INI_FILENAME = 'ricgraph.ini'

# This one separates value & name in property _key of a node.
RICGRAPH_KEY_SEPARATOR = '|'
# If we find RICGRAPH_KEY_SEPARATOR in a string, replace it with this one.
RICGRAPH_KEY_SEPARATOR_REPLACEMENT = '_'

# For a non-unique 'value' field, this one separates 'value' & the
# unique string to concatenate. It may not be RICGRAPH_KEY_SEPARATOR.
RICGRAPH_VALUE_SEPARATOR = '#'
# If we find RICGRAPH_VALUE_SEPARATOR in 'value', replace it with this one.
RICGRAPH_VALUE_SEPARATOR_REPLACEMENT = '_'

# Used for some loop iterations, in case no max iteration for such a loop is specified.
A_LARGE_NUMBER = 9999999999

# The 'unknown' value of a property. For e.g. 'access' and 'license' property.
RICGRAPH_UNKNOWN = 'unknown'

# For the REST API, we need to return an HTTP response status code. These are
# listed on https://www.iana.org/assignments/http-status-codes/http-status-codes.xhtml.
# For Ricgraph, we only use one HTTP response status code:
# https://www.rfc-editor.org/rfc/rfc9110.html#name-200-ok.
HTTP_RESPONSE_OK = 200
# We use these if an item cannot be found. They should be in the 2xx series
# since we still return a valid HTTP response. These are in the "unassigned" range,
# which may be freely used.
HTTP_RESPONSE_NOTHING_FOUND = 250
HTTP_RESPONSE_INVALID_SEARCH = 251

# The dict '_ricgraph_cache' is used to cache IDs to nodes. This is the cache size.
# The dict itself is defined in ricgraph_cache.py.
# This dict will be emptied if it reaches this number of elements.
# A cache entry is approx. 20 - 30 bytes. 30 x 2000000 ~ 60MB.
MAX_NODES_CACHE_KEY_ID = 2000000

# This is the maximum pool size for Memcached PooledClient().
# max_pool_size is a per-worker setting, not a global one.
# Various sources suggest that value 2 seems fine.
MEMCACHED_MAX_POOL_SIZE = 2

# In merge_two_nodes(node_merge_from, node_merge_to), we are constructing a list of
# all the nodes that are to be merged with node_merge_to, to add to property _history
# in that node. This value restricts the length of that list (to prevent property
# values that are too long).
MAX_NR_HISTORYITEMS_TO_ADD = 50

# The maximum length of the organization abbreviation.
MAX_ORG_ABBREVIATION_LENGTH = 4

# Person-root nodes are generated by Ricgraph. Make sure they have a source system.
SOURCE_RICGRAPH = 'Ricgraph generated'
# It is also possible to import nodes. They will have this source system.
# It is a design decision to also add this source if the node is already
# in Ricgraph, since in this case the behavior is analogous to nodes
# that are imported from multiple source systems.
SOURCE_IMPORTED = 'Ricgraph imported'

# For harvesting JSON, to be able to harvest based on source,
# only used in harvest_json() and the scripts that call it.
# Not every source uses the same harvest URL-keywords.
HARVEST_JSON_SOURCE_OPENALEX = 'OpenAlex'
HARVEST_JSON_SOURCE_PURE = 'Pure'
HARVEST_JSON_SOURCE_RSD = 'Research Software Directory'
HARVEST_JSON_SOURCE_ALL = \
    [HARVEST_JSON_SOURCE_OPENALEX,
     HARVEST_JSON_SOURCE_PURE,
     HARVEST_JSON_SOURCE_RSD]

# ########################################################################
# For pretty formatting of Cypher queries.
CYPHER_KEYWORDS = {"MATCH", "OPTIONAL MATCH", "WHERE", "RETURN", "WITH",
                   "CREATE", "MERGE", "DELETE", "DETACH DELETE", "SET",
                   "REMOVE", "ORDER BY", "SKIP", "LIMIT", "UNWIND",
                   "CALL", "YIELD", "UNION", "FOREACH", "LOAD CSV",
                   "ON CREATE SET", "ON MATCH SET"}
CYPHER_KEYWORDS_OPERATORS = {"STARTS WITH", "ENDS WITH", "CONTAINS"}
CYPHER_KEYWORDS_ALL = sorted(CYPHER_KEYWORDS | CYPHER_KEYWORDS_OPERATORS,
                             key=len,
                             reverse=True)
PATTERN_QUOTED_STRING = r'["\'].*?["\']'
PATTERN_KEYWORDS = '|'.join(
    r'(?<![A-Za-z])' + escape(t) + r'(?![A-Za-z])'
    for t in CYPHER_KEYWORDS_ALL
)
CYPHER_QUERY_SPLITTER = compile(
    r'(' + PATTERN_QUOTED_STRING + '|' + PATTERN_KEYWORDS + ')',
    IGNORECASE
)


# ########################################################################
# Research result related constants.
# ########################################################################

# ########################################################################
# The naming scheme is:
# general group name_property name in Ricgraph nodes_name of entity.
# 'General group name': e.g. RESEARCHRESULT, PERSON, ORGANIZATION.
# 'Property name in Ricgraph nodes': now either CATEGORY or VALUE,
# corresponding to the 'name' and 'category' fields in a node.
# 'Name of entity': e.g. JOURNAL_ARTICLE, PERSON, ORGANIZATION.
# This may lead to what seem to be silly names (PERSON_CATEGORY_PERSON),
# but this scheme has been chosen because it is extendable and compares
# favorably with items in the RESEARCHRESULTs group
# (RESEARCHRESULT_CATEGORY_JOURNAL_ARTICLE).
# ########################################################################

# ########################################################################
# Research result types used in Ricgraph (category property).
# In Ricgraph, we use the general wording "research result" for anything
# that may be in any way the result of some research activity, direct
# or indirect.
# That means, that e.g. press media items, on which a researcher may
# not have any influence (e.g. an article in a newspaper) are also
# considered to be research results.
#
# Harvested sources most often have a type for a research result.
# In a harvest script for a certain source, you specify a mapping
# from the names used in the source you harvest, to the values below.
# This ensures that Ricgraph uses the same wording for types of
# research results harvested from different sources.
#
# An example mapping may look like this:
# mapping = {
#    'book': RESEARCHRESULT_CATEGORY_BOOK,
#    'data set': RESEARCHRESULT_CATEGORY_DATASET,
#    'software': RESEARCHRESULT_CATEGORY_SOFTWARE
# }
#
# Call the function lookup_item_in_mapping() to do this mapping.
# If you add a type, also add it to RESEARCHRESULT_CATEGORY_ALL.
# If you add a type that is a publication, also add it to RESEARCHRESULT_CATEGORY_PUBLICATION.
#
# RESEARCHRESULT_CATEGORY_* are used in the Ricgraph 'category' field.
#
# This list is inspired by the Strategy Evaluation Protocol 2021-2027
# https://www.universiteitenvannederland.nl/files/documenten/Domeinen/Onderzoek/SEP_2021-2027.pdf,
# Appendix E2.
RESEARCHRESULT_CATEGORY_ABSTRACT = 'abstract'
RESEARCHRESULT_CATEGORY_ARTEFACT = 'artefact'
RESEARCHRESULT_CATEGORY_BOOK = 'book'
RESEARCHRESULT_CATEGORY_BOOKCHAPTER = 'book chapter'
RESEARCHRESULT_CATEGORY_CONFERENCE_ARTICLE = 'conference article'
RESEARCHRESULT_CATEGORY_DATASET = 'data set'
RESEARCHRESULT_CATEGORY_DESIGN = 'design'
RESEARCHRESULT_CATEGORY_DIGITAL_VISUAL_PRODUCT = 'digital or visual product'
RESEARCHRESULT_CATEGORY_EDITORIAL = 'editorial'
RESEARCHRESULT_CATEGORY_ENTRY = 'entry for encyclopedia or dictionary'
RESEARCHRESULT_CATEGORY_EXHIBITION_PERFORMANCE = 'exhibition or performance'
RESEARCHRESULT_CATEGORY_JOURNAL_ARTICLE = 'journal article'
RESEARCHRESULT_CATEGORY_LETTER = 'letter to the editor'
RESEARCHRESULT_CATEGORY_MEMORANDUM = 'memorandum'
RESEARCHRESULT_CATEGORY_METHOD_DESCRIPTION = 'method description'
RESEARCHRESULT_CATEGORY_MODEL = 'model'
RESEARCHRESULT_CATEGORY_OTHER_CONTRIBUTION = 'other contribution'
RESEARCHRESULT_CATEGORY_PATENT = 'patent'
RESEARCHRESULT_CATEGORY_PHDTHESIS = 'PhD thesis'
RESEARCHRESULT_CATEGORY_POSTER = 'poster'
RESEARCHRESULT_CATEGORY_PREPRINT = 'preprint'
RESEARCHRESULT_CATEGORY_PRESENTATION = 'presentation'
RESEARCHRESULT_CATEGORY_PRESS_MEDIA = 'press media'
RESEARCHRESULT_CATEGORY_REGISTERED_REPORT = 'registered report'
RESEARCHRESULT_CATEGORY_REPORT = 'report'
RESEARCHRESULT_CATEGORY_RETRACTION = 'retraction'
RESEARCHRESULT_CATEGORY_REVIEW = 'review'
RESEARCHRESULT_CATEGORY_SOFTWARE = 'software'
RESEARCHRESULT_CATEGORY_STANDARD = 'standard'
RESEARCHRESULT_CATEGORY_STUDY_REGISTRATION = 'study registration'
RESEARCHRESULT_CATEGORY_THESIS = 'thesis'
RESEARCHRESULT_CATEGORY_WEBSITE = 'website or web publication'


# If you add something here, you may also want to add it to
# one or more of
# RESEARCHRESULT_CATEGORY_PUBLICATION,
# RESEARCHRESULT_CATEGORY_RESEARCH_MATERIAL,
# RESEARCHRESULT_CATEGORY_REPORTING_MATERIAL,
# RESEARCHRESULT_CATEGORY_ENGAGEMENT_MATERIAL.
RESEARCHRESULT_CATEGORY_ALL = [
    RESEARCHRESULT_CATEGORY_ABSTRACT,
    RESEARCHRESULT_CATEGORY_ARTEFACT,
    RESEARCHRESULT_CATEGORY_BOOK,
    RESEARCHRESULT_CATEGORY_BOOKCHAPTER,
    RESEARCHRESULT_CATEGORY_CONFERENCE_ARTICLE,
    RESEARCHRESULT_CATEGORY_DATASET,
    RESEARCHRESULT_CATEGORY_DESIGN,
    RESEARCHRESULT_CATEGORY_DIGITAL_VISUAL_PRODUCT,
    RESEARCHRESULT_CATEGORY_EDITORIAL,
    RESEARCHRESULT_CATEGORY_ENTRY,
    RESEARCHRESULT_CATEGORY_EXHIBITION_PERFORMANCE,
    RESEARCHRESULT_CATEGORY_JOURNAL_ARTICLE,
    RESEARCHRESULT_CATEGORY_LETTER,
    RESEARCHRESULT_CATEGORY_MEMORANDUM,
    RESEARCHRESULT_CATEGORY_METHOD_DESCRIPTION,
    RESEARCHRESULT_CATEGORY_MODEL,
    RESEARCHRESULT_CATEGORY_OTHER_CONTRIBUTION,
    RESEARCHRESULT_CATEGORY_PATENT,
    RESEARCHRESULT_CATEGORY_PHDTHESIS,
    RESEARCHRESULT_CATEGORY_POSTER,
    RESEARCHRESULT_CATEGORY_PREPRINT,
    RESEARCHRESULT_CATEGORY_PRESENTATION,
    RESEARCHRESULT_CATEGORY_PRESS_MEDIA,
    RESEARCHRESULT_CATEGORY_REGISTERED_REPORT,
    RESEARCHRESULT_CATEGORY_REPORT,
    RESEARCHRESULT_CATEGORY_RETRACTION,
    RESEARCHRESULT_CATEGORY_REVIEW,
    RESEARCHRESULT_CATEGORY_SOFTWARE,
    RESEARCHRESULT_CATEGORY_STANDARD,
    RESEARCHRESULT_CATEGORY_STUDY_REGISTRATION,
    RESEARCHRESULT_CATEGORY_THESIS,
    RESEARCHRESULT_CATEGORY_WEBSITE
]

# A researchresult_category_active is defined in collect_ricgraph_nodeinfo().
# These are elements of RESEARCHRESULT_CATEGORY_ALL that are present in your Ricgraph.
# I.e., those have been harvested from the source systems that you chose to harvest.

RESEARCHRESULT_CATEGORY_PUBLICATION = [
    RESEARCHRESULT_CATEGORY_ABSTRACT,
    RESEARCHRESULT_CATEGORY_BOOK,
    RESEARCHRESULT_CATEGORY_BOOKCHAPTER,
    RESEARCHRESULT_CATEGORY_CONFERENCE_ARTICLE,
    RESEARCHRESULT_CATEGORY_EDITORIAL,
    RESEARCHRESULT_CATEGORY_ENTRY,
    RESEARCHRESULT_CATEGORY_JOURNAL_ARTICLE,
    RESEARCHRESULT_CATEGORY_LETTER,
    RESEARCHRESULT_CATEGORY_MEMORANDUM,
    RESEARCHRESULT_CATEGORY_METHOD_DESCRIPTION,
    RESEARCHRESULT_CATEGORY_PATENT,
    RESEARCHRESULT_CATEGORY_PHDTHESIS,
    RESEARCHRESULT_CATEGORY_POSTER,
    RESEARCHRESULT_CATEGORY_PREPRINT,
    RESEARCHRESULT_CATEGORY_PRESENTATION,
    RESEARCHRESULT_CATEGORY_REGISTERED_REPORT,
    RESEARCHRESULT_CATEGORY_REPORT,
    RESEARCHRESULT_CATEGORY_RETRACTION,
    RESEARCHRESULT_CATEGORY_REVIEW,
    RESEARCHRESULT_CATEGORY_STANDARD,
    RESEARCHRESULT_CATEGORY_STUDY_REGISTRATION,
    RESEARCHRESULT_CATEGORY_THESIS
]

# A researchresult_category_active is defined in collect_ricgraph_nodeinfo().
# These are elements of RESEARCHRESULT_CATEGORY_PUBLICATION that are present in your Ricgraph.
# I.e., those have been harvested from the source systems that you chose to harvest.


# ########################################################################
# Research result types related to open science monitoring (category property).
# ########################################################################
RESEARCHRESULT_CATEGORY_RESEARCH_MATERIAL = [
    RESEARCHRESULT_CATEGORY_DATASET,
    RESEARCHRESULT_CATEGORY_SOFTWARE
]

RESEARCHRESULT_CATEGORY_REPORTING_MATERIAL = [
    RESEARCHRESULT_CATEGORY_ABSTRACT,
    RESEARCHRESULT_CATEGORY_ARTEFACT,
    RESEARCHRESULT_CATEGORY_BOOK,
    RESEARCHRESULT_CATEGORY_BOOKCHAPTER,
    RESEARCHRESULT_CATEGORY_CONFERENCE_ARTICLE,
    RESEARCHRESULT_CATEGORY_DESIGN,
    RESEARCHRESULT_CATEGORY_EDITORIAL,
    RESEARCHRESULT_CATEGORY_ENTRY,
    RESEARCHRESULT_CATEGORY_JOURNAL_ARTICLE,
    RESEARCHRESULT_CATEGORY_LETTER,
    RESEARCHRESULT_CATEGORY_MEMORANDUM,
    RESEARCHRESULT_CATEGORY_METHOD_DESCRIPTION,
    RESEARCHRESULT_CATEGORY_OTHER_CONTRIBUTION,
    RESEARCHRESULT_CATEGORY_PHDTHESIS,
    RESEARCHRESULT_CATEGORY_POSTER,
    RESEARCHRESULT_CATEGORY_PREPRINT,
    RESEARCHRESULT_CATEGORY_PRESENTATION,
    RESEARCHRESULT_CATEGORY_REGISTERED_REPORT,
    RESEARCHRESULT_CATEGORY_REPORT,
    RESEARCHRESULT_CATEGORY_RETRACTION,
    RESEARCHRESULT_CATEGORY_REVIEW,
    RESEARCHRESULT_CATEGORY_STANDARD,
    RESEARCHRESULT_CATEGORY_STUDY_REGISTRATION,
    RESEARCHRESULT_CATEGORY_THESIS
]

RESEARCHRESULT_CATEGORY_ENGAGEMENT_MATERIAL = [
    RESEARCHRESULT_CATEGORY_DIGITAL_VISUAL_PRODUCT,
    RESEARCHRESULT_CATEGORY_EXHIBITION_PERFORMANCE,
    RESEARCHRESULT_CATEGORY_MODEL,
    RESEARCHRESULT_CATEGORY_PATENT,
    RESEARCHRESULT_CATEGORY_PRESS_MEDIA,
    RESEARCHRESULT_CATEGORY_WEBSITE
]


# ########################################################################
# Competence related constants (category property).
# ########################################################################
COMPETENCE_CATEGORY_COMPETENCE= 'competence'
COMPETENCE_CATEGORY_ALL = [
    COMPETENCE_CATEGORY_COMPETENCE
]


# ########################################################################
# Person related constants (category property).
# ########################################################################
PERSON_CATEGORY_PERSON = 'person'
PERSON_CATEGORY_ALL = [
    COMPETENCE_CATEGORY_COMPETENCE,
    PERSON_CATEGORY_PERSON
]


# ########################################################################
# Organization related constants (category property).
# ########################################################################
ORGANIZATION_CATEGORY_ORGANIZATION = 'organization'
ORGANIZATION_CATEGORY_ALL = [
    ORGANIZATION_CATEGORY_ORGANIZATION
]


# ########################################################################
# Project related constants (category property).
# ########################################################################
PROJECT_CATEGORY_PROJECT = 'project'
PROJECT_CATEGORY_ALL = [
    PROJECT_CATEGORY_PROJECT
]


# ########################################################################
# Person related constants (name property).
# ########################################################################
PERSON_NAME_PERSON_ROOT = 'person-root'
PERSON_NAME_PERSON_ROOT_LIST = [
    PERSON_NAME_PERSON_ROOT
]


# ########################################################################
# Node labels in Cypher.
# ########################################################################
# The following lists are used to assign labels to nodes.
# Using labels, Cypher queries can run faster.
# Suppose node1-[]->node2. If node2 has a label, and the Cypher
# query uses that label, only the links to the node2's of that label
# are traversed, and not the links to node2's that have a different label.
# In some cases, you might want to define an index on a node label.
# Indexes are created in ricgraph_create_indexes().
# The first list is related to node property 'name', the second
# to node property 'category'.
#
# All nodes have label RicgraphNode.
# The labels are set in cypher_create_node().
# For a merge of two nodes, they are not checked, because it is assumed
# that only nodes of the same type (i.e. with the same node labels)
# are merged.
# ########################################################################
NODELABELS_NAME = [
    {'namelist': PERSON_NAME_PERSON_ROOT_LIST,
     'nodelabel_for_namelist': 'RicgraphPersonRoot'}
]

NODELABELS_CATEGORY = [
    {'categorylist': PERSON_CATEGORY_ALL,
     'nodelabel_for_categorylist': 'RicgraphPerson'},
    {'categorylist': ORGANIZATION_CATEGORY_ALL,
     'nodelabel_for_categorylist': 'RicgraphOrganization'},
    {'categorylist': RESEARCHRESULT_CATEGORY_ALL,
     'nodelabel_for_categorylist': 'RicgraphResearchResult'},
    {'categorylist': COMPETENCE_CATEGORY_ALL,
     'nodelabel_for_categorylist': 'RicgraphCompetence'}
]


# ########################################################################
# License related constants.
# ########################################################################
# For the full SPDX license list, see https://spdx.org/licenses.
# Their names and spellings are used.
# For software licenses: https://opensource.org/licenses.

# This one should have '-only' or '-or-later' added, but
# the source systems do not specify.
LICENSE_AGPL_30 = 'AGPL-3.0'

LICENSE_APACHE_20 = 'Apache-2.0'
LICENSE_BSD_2 = 'BSD-2-Clause'
LICENSE_BSD_3 = 'BSD-3-Clause'
LICENSE_CC0_10 = 'CC0-1.0'

# A distinction is made between CC licenses that specify a
# version number and CC licenses that do not.
LICENSE_CC_BY = 'CC-BY'
LICENSE_CC_BY_40 = 'CC-BY-4.0'
LICENSE_CC_BY_NC = 'CC-BY-NC'
LICENSE_CC_BY_NC_ND = 'CC-BY-NC-ND'
LICENSE_CC_BY_NC_SA = 'CC-BY-NC-SA'
LICENSE_CC_BY_ND = 'CC-BY-ND'
LICENSE_CC_BY_SA = 'CC-BY-SA'

# These should have '-only' or '-or-later' added, but
# the source systems do not specify.
LICENSE_GPL_20 = 'GPL-2.0'
LICENSE_GPL_30 = 'GPL-3.0'
LICENSE_LGPL_21 = 'LGPL-2.1'
LICENSE_LGPL_30 = 'LGPL-3.0'

LICENSE_MIT = 'MIT'

# This one is not an official SPDX license name, but it
# appears in our source systems.
LICENSE_MULTIPLE = 'multiple'

LICENSE_ODBL_10 = 'ODbL-1.0'
LICENSE_ODC_BY_10 = 'ODC-By-1.0'

# These are not official SPDX license names, but they
# appear in our source systems.
LICENSE_OPEN_ACCESS = 'open access'
LICENSE_TAVERNE = 'Taverne (not for re-use)'

# Fall back if no license is obtained from a source system.
LICENSE_UNKNOWN = RICGRAPH_UNKNOWN

LICENSE_ALL = [
    LICENSE_AGPL_30,
    LICENSE_APACHE_20,
    LICENSE_BSD_2,
    LICENSE_BSD_3,
    LICENSE_CC0_10,
    LICENSE_CC_BY,
    LICENSE_CC_BY_40,
    LICENSE_CC_BY_NC,
    LICENSE_CC_BY_NC_ND,
    LICENSE_CC_BY_NC_SA,
    LICENSE_CC_BY_ND,
    LICENSE_CC_BY_SA,
    LICENSE_GPL_20,
    LICENSE_GPL_30,
    LICENSE_LGPL_21,
    LICENSE_LGPL_30,
    LICENSE_MIT,
    LICENSE_MULTIPLE,
    LICENSE_ODBL_10,
    LICENSE_ODC_BY_10,
    LICENSE_OPEN_ACCESS,
    LICENSE_TAVERNE,
    LICENSE_UNKNOWN
]

# ########################################################################
# Access related constants.
# ########################################################################
ACCESS_CLOSED = 'closed'
ACCESS_EMBARGOED = 'embargoed'
ACCESS_OPEN = 'open'
ACCESS_RESTRICTED = 'restricted'
ACCESS_UNKNOWN = RICGRAPH_UNKNOWN

ACCESS_ALL = [
    ACCESS_CLOSED,
    ACCESS_EMBARGOED,
    ACCESS_OPEN,
    ACCESS_RESTRICTED,
    ACCESS_UNKNOWN
]

