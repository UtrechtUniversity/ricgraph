# ########################################################################
#
# Ricgraph - Research in context graph
#
# ########################################################################
#
# MIT License
# 
# Copyright (c) 2024, 2026 Rik D.T. Janssen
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
# Construct a Ricgraph from a csv file.
# Nodes and edges are inserted with Ricgraph calls. That means,
# that nodes are inserted in pairs. If a node is not connected to another
# node, it will not be created. This is due to the way Ricgraph works.
# This script is different compared to ricgraph_export_raw_to_csv.py and
# ricgraph_import_raw_from_csv.py, since these export/import with Cypher
# calls.
#
# If one needs multiple links in url_main, url_other, or url_asset,
# multiple inserts in Ricgraph need to be done (just like the harvest
# scripts do). So it is not allowed that the import file has a
# list in e.g. column url_other.
#
# Original version Rik D.T. Janssen, October 2024.
# Updated December 2026.
#
# ########################################################################
#
# Usage
# construct_ricgraph_from_csv.py [options]
#
# Options:
#   --empty_ricgraph <yes|no>
#           'yes': Ricgraph will be emptied before importing.
#           'no': Ricgraph will not be emptied before importing.
#           If this option is not present, the script will prompt the user
#           what to do.
#   --filename <filename>
#           Import nodes and edges from a csv file starting with <filename>.
#
# ########################################################################

import os.path
import sys
import ricgraph as rcg
import ast


# Extension of nodes and edges filename.
FILENAME_NODES_EXTENSION = '-nodes.csv'
FILENAME_EDGES_EXTENSION = '-edges.csv'

# Node names that will not be imported.
# _source will be set as 'Imported', and _history
# will be set by Ricgraph (as 'Created...').
PROPERTIES_NOT_IMPORTED = ['_key', 'source_event', 'history_event',
                           '_source', '_history', 'node_labels']


def convert_string_to_list(cell):
    """
    Function to convert a string to a list if it starts with '['.

    :param cell: A cell in a dataframe.
    :return: Either the list, or the original value.
    """
    if isinstance(cell, str) and cell.startswith('['):
        try:
            return ast.literal_eval(cell)
        except (ValueError, SyntaxError):
            return cell
    return cell


# ############################################
# ################### main ###################
# ############################################
rcg.print_commandline_arguments(argument_list=sys.argv)

print('\nYou need to specify a filename. This name will be used for')
print('importing the nodes and edges.')
print('If you enter an empty value, this script will exit.')
filename = rcg.get_commandline_argument_filename(argument_list=sys.argv)
if filename == '':
    print('Exiting.\n')
    exit(1)

filename_nodes = filename + FILENAME_NODES_EXTENSION
filename_edges = filename + FILENAME_EDGES_EXTENSION

if not os.path.isfile(path=filename_nodes):
    print('Error: import filename for nodes "' + filename_nodes + '" not found, exiting.')
    exit(1)
if not os.path.isfile(path=filename_edges):
    print('Error: import filename for edges "' + filename_edges + '" not found, exiting.')
    exit(1)

print('Filename used for nodes: "' + filename_nodes + '", for edges: "'
      + filename_edges + '".')

print('\nPreparing graph...')
graph = rcg.open_ricgraph()

empty_graph = rcg.get_commandline_argument_empty_ricgraph(argument_list=sys.argv)
if empty_graph == 'yes' or empty_graph == 'no':
    rcg.empty_ricgraph(answer=empty_graph)
else:
    print('Exiting.\n')
    exit(1)

print('If you import a large number of nodes or edges, this script may crash due to')
print('shortage of memory. In that case, you may want to set a limit in this script.\n')

# Import all values as string (i.e., also the year which might otherwise be read as an int).
df_nodes = rcg.read_dataframe_from_csv(filename=filename_nodes, datatype=str)
df_edges = rcg.read_dataframe_from_csv(filename=filename_edges, datatype=str)

all_properties = list(rcg.get_ricgraph_properties_standard()
                      + rcg.get_ricgraph_properties_additional()
                      + rcg.get_ricgraph_properties_hidden())

common_properties = list(set(all_properties) & set(PROPERTIES_NOT_IMPORTED))
properties_to_import = list(set(all_properties) - set(PROPERTIES_NOT_IMPORTED))
for property_name in common_properties:
    print('Found property "' + property_name + '", this property will be skipped on import.')
# Make sure every column we expect is in df_nodes.
for prop in properties_to_import:
    if prop not in df_nodes.columns:
        df_nodes[prop] = None

# Cleanup.
df_nodes = df_nodes.replace(to_replace='unknown', value='')
# dropna(how='all'): drop row if all row values contain NaN.
df_nodes = df_nodes.dropna(axis=0, how='all')
df_nodes = df_nodes.drop_duplicates(keep='first', ignore_index=True)
df_nodes = df_nodes.fillna(value='')
df_nodes = df_nodes.map(convert_string_to_list)

df_edges = df_edges.replace(to_replace='unknown', value='')
df_edges = df_edges.dropna(axis=0, how='all')
df_edges = df_edges.drop_duplicates(keep='first', ignore_index=True)
df_edges = df_edges.fillna(value='')

if df_nodes['name'].str.contains(rcg.PERSON_NAME_PERSON_ROOT).any():
    # The first part creates a boolean Series indicating whether each cell
    # contains 'person-root'. '.any()' checks if any of those boolean values are True.
    print('\nError: one or more of the nodes to import in file "' + filename_nodes
          + '" has name "person-root" which is not allowed, exiting.')
    exit(1)

if df_edges['name_from'].str.contains(rcg.PERSON_NAME_PERSON_ROOT).any() \
        or df_edges['name_to'].str.contains(rcg.PERSON_NAME_PERSON_ROOT).any():
    print('\nError: one or more of the edges to import in file "' + filename_edges
          + '" has name "person-root" which is not allowed, exiting.')
    exit(1)

# Merge edges with nodes to get details for name_from and value_from.
merged = df_edges.merge(df_nodes, left_on=['name_from', 'value_from'], right_on=['name', 'value'], how='left')
merged = merged.rename(columns={'name_from': 'name1',
                                'category': 'category1',
                                'value_from': 'value1',
                                'comment': 'comment1',
                                'year': 'year1',
                                'license': 'license1',
                                'access': 'access1',
                                'url_main': 'url_main1',
                                'url_other': 'url_other1',
                                'url_asset': 'url_asset1'})

# Reorder.
merged = merged[['name_to', 'value_to',
                 'name1', 'category1', 'value1',
                 'comment1', 'year1', 'license1', 'access1',
                 'url_main1', 'url_other1', 'url_asset1']]

# Merge again to get details for name2 and value2.
result = merged.merge(df_nodes, left_on=['name_to', 'value_to'], right_on=['name', 'value'], how='left')
result = result.rename(columns={'name_to': 'name2',
                                'category': 'category2',
                                'value_to': 'value2',
                                'comment': 'comment2',
                                'year': 'year2',
                                'license': 'license2',
                                'access': 'access2',
                                'url_main': 'url_main2',
                                'url_other': 'url_other2',
                                'url_asset': 'url_asset2'})

# Add _source (via source_event).
result['source_event1'] = rcg.SOURCE_IMPORTED
result['source_event2'] = rcg.SOURCE_IMPORTED

# Select relevant columns for the final result DataFrame, and reorder.
result = result[['name1', 'category1', 'value1',
                 'comment1', 'year1', 'license1', 'access1',
                 'url_main1', 'url_other1', 'url_asset1', 'source_event1',
                 'name2', 'category2', 'value2',
                 'comment2', 'year2', 'license2', 'access2',
                 'url_main2', 'url_other2', 'url_asset2', 'source_event2']]

print('\nThere are ' + str(len(df_nodes)) + ' nodes and ' + str(len(df_edges)) + ' edges in the import files.')
print('This results in ' + str(len(result)) + ' nodepairs to be inserted in Ricgraph.\n')
print('The following nodepairs will be inserted in Ricgraph at ' + rcg.timestamp() + ':')
print(result)
rcg.create_nodepairs_and_edges_df(left_and_right_nodepairs=result)
print('\nDone at ' + rcg.timestamp() + '.\n')

rcg.close_ricgraph()
