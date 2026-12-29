"""
Graph visualization module
"""
from typing import Optional, Dict, Any
import networkx as nx
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.lines import Line2D
from pathlib import Path

from log import setup_logger

logger = setup_logger(__name__)


class GraphVisualizer:
    """Visualize transaction graphs"""

    # Node color scheme: one saturated hue per type so nodes stay distinguishable
    NODE_COLORS = {
        'transaction': '#D32F2F',      # Red
        'wallet': '#1565C0',           # Blue
        'token_account': '#F57C00',    # Orange
        'mint': '#FBC02D',             # Yellow
        'program': '#2E7D32',          # Green
        'swap': '#7B1FA2',             # Purple
        'unknown': '#616161'           # Gray
    }

    # Edge colors: distinct hues per semantic group, paired with line styles below
    EDGE_COLORS = {
        'transfer': '#E91E63',         # Pink (token transfer)
        'sol_transfer': '#039BE5',     # Blue (SOL transfer)
        'initiates': '#F4511E',        # Deep orange (tx initiates program)
        'invoke': '#FFA000',           # Amber (program invokes program, CPI)
        'own': '#43A047',              # Green (ownership)
        'has_mint': '#0097A7',         # Cyan (mint association)
        'signer': '#00BFA5',           # Turquoise (tx signer/fee payer)
        'executes': '#6A1B9A',         # Deep purple (tx executes swap)
        'via': '#9575CD',              # Light purple (swap served by program)
        'precedes': '#37474F',         # Dark slate (tx ordering in slot)
        'touches': '#90A4AE',          # Blue gray (tx/swap touches entity, touches_*)
        'default': '#78909C'           # Gray
    }

    # Edge line styles: second visual channel so edges sharing similar hues still differ
    EDGE_STYLES = {
        'transfer': 'solid',
        'sol_transfer': 'solid',
        'initiates': 'solid',
        'invoke': (0, (6, 2)),         # long dash
        'own': (0, (1, 1.5)),          # dotted
        'has_mint': (0, (5, 1, 1, 1)), # dash-dot
        'signer': (0, (3, 1.5)),       # short dash
        'executes': 'solid',
        'via': (0, (1, 1.5)),          # dotted
        'precedes': (0, (5, 1, 1, 1)), # dash-dot
        'touches': (0, (1, 1.5)),      # dotted
        'default': 'solid'
    }

    def __init__(self):
        logger.info("Initialized GraphVisualizer")

    def visualize(self, G: nx.MultiDiGraph,
                  output_path: Optional[str] = None,
                  figsize: tuple = (16, 12),
                  show_labels: bool = True,
                  layout: str = 'spring',
                  node_size: int = 800,
                  font_size: int = 8) -> None:
        """
        Visualize transaction graph

        Args:
            G: NetworkX graph to visualize
            output_path: Path to save figure. If None, displays interactively
            figsize: Figure size (width, height)
            show_labels: Whether to show node labels
            layout: Layout algorithm ('spring', 'circular', 'hierarchical')
            node_size: Size of nodes (smaller for large graphs)
            font_size: Font size for labels (smaller for large graphs)
        """
        if G.number_of_nodes() == 0:
            logger.warning("Graph is empty, nothing to visualize")
            return

        graph_type = G.graph.get('graph_type', 'single_transaction')
        signature = G.graph.get('signature', 'unknown')

        if graph_type == 'slot_merged':
            logger.info(f"Visualizing merged slot graph: slot {G.graph.get('slot')}")
        else:
            logger.info(f"Visualizing graph for transaction: {signature}")

        # Create figure
        _, ax = plt.subplots(figsize=figsize)

        # Choose layout
        if layout == 'spring':
            pos = nx.spring_layout(G, k=2, iterations=50, seed=42)
        elif layout == 'circular':
            pos = nx.circular_layout(G)
        elif layout == 'hierarchical':
            pos = self._hierarchical_layout(G)
        else:
            pos = nx.spring_layout(G, seed=42)

        # Track which node/edge types actually appear in the graph
        present_node_types = {d.get('node_type', 'unknown') for _, d in G.nodes(data=True)}
        present_edge_types = {d.get('edge_type', 'default') for _, _, _, d in
                              G.edges(keys=True, data=True)}

        # Draw nodes by type
        for node_type, color in self.NODE_COLORS.items():
            nodes = [n for n, d in G.nodes(data=True) if d.get('node_type') == node_type]
            if nodes:
                # Swap events are highlighted with a larger size and a thick dark border
                is_swap = node_type == 'swap'
                node_collection = nx.draw_networkx_nodes(
                                      G, pos, nodelist=nodes,
                                      node_color=color,
                                      node_size=node_size * 1.6 if is_swap else node_size,
                                      edgecolors='#212121',
                                      linewidths=2.0 if is_swap else 0.8,
                                      alpha=1.0, ax=ax)
                # Nodes sit above edges so crossing lines never hide node colors
                node_collection.set_zorder(3)

        # Draw edges grouped by (color, line style) so edges sharing a hue stay apart
        edges_by_style = {}
        for u, v, k, d in G.edges(keys=True, data=True):
            edge_type = d.get('edge_type', 'default')
            key_style = (self._edge_color(edge_type), self._edge_style(edge_type))
            edges_by_style.setdefault(key_style, []).append((u, v, k))

        # Keep arrow heads outside the node markers so they stay visible
        arrow_margin = int(node_size ** 0.5 / 2) + 4
        for (color, linestyle), edges in edges_by_style.items():
            edge_artists = nx.draw_networkx_edges(
                                  G, pos, edgelist=edges,
                                  edge_color=color, style=linestyle, arrows=True,
                                  arrowstyle='-|>', arrowsize=25, width=2.2,
                                  alpha=0.85, connectionstyle='arc3,rad=0.1',
                                  node_size=node_size,
                                  min_source_margin=arrow_margin,
                                  min_target_margin=arrow_margin, ax=ax)
            for artist in edge_artists:
                artist.set_zorder(1)

        # Draw labels
        if show_labels:
            # Node labels (swap nodes show buy/sell/swap + DEX program name)
            node_labels = {node: self._node_label(node, data)
                          for node, data in G.nodes(data=True)}
            label_artists = nx.draw_networkx_labels(G, pos, node_labels, font_size=font_size,
                                                   font_weight='bold', ax=ax)
            # White halo keeps labels readable on the saturated node colors
            for text in label_artists.values():
                text.set_path_effects([pe.withStroke(linewidth=2.5, foreground='white')])

            # Edge labels (instruction names for invocations, swap relations)
            edge_labels = {}
            for u, v, key, data in G.edges(keys=True, data=True):
                edge_type = data.get('edge_type')

                # Show instruction type for invoke/initiates edges
                if edge_type in ['invoke', 'initiates']:
                    instruction_type = data.get('instruction_type')
                    depth = data.get('depth', 1)

                    if instruction_type:
                        # Parsed instruction - show type
                        label = f"{instruction_type}"
                        if depth > 1:
                            label += f" (d={depth})"
                    else:
                        # Unparsed instruction - show data prefix
                        instruction_data = data.get('data', '')
                        if instruction_data:
                            # Show first 8 characters of base58 data
                            label = f"{instruction_data[:8]}..."
                        else:
                            label = "unknown"

                        if depth > 1:
                            label += f" (d={depth})"

                    edge_labels[(u, v, key)] = label

                # Swap execution: tx -> swap node
                elif edge_type == 'executes':
                    edge_labels[(u, v, key)] = f"swap#{data.get('outer_index', '?')}"

                # Swap -> DEX program
                elif edge_type == 'via':
                    edge_labels[(u, v, key)] = "via"

                # Slot ordering between consecutive transactions
                elif edge_type == 'precedes':
                    edge_labels[(u, v, key)] = f"gap={data.get('gap', 1)}"

            # Draw edge labels with background
            if edge_labels:
                nx.draw_networkx_edge_labels(
                    G, pos, edge_labels,
                    font_size=7, font_color='darkred',
                    bbox=dict(boxstyle='round,pad=0.3', facecolor='white',
                             edgecolor='none', alpha=0.8),
                    ax=ax
                )

        # Add title with graph info
        graph_type = G.graph.get('graph_type', 'single_transaction')
        swap_count = sum(1 for _, d in G.nodes(data=True) if d.get('node_type') == 'swap')

        if graph_type == 'slot_merged':
            title = f"Slot Merged Graph\n"
            title += f"Slot: {G.graph.get('slot', 'N/A')} | "
            title += f"Transactions: {G.graph.get('num_transactions_valid', 0)}/{G.graph.get('num_transactions_total', 0)} | "
            title += f"Nodes: {G.number_of_nodes()} | "
            title += f"Edges: {G.number_of_edges()} | "
            title += f"Swaps: {swap_count}"
        else:
            title = f"Transaction Graph\n"
            title += f"Signature: {signature[:32]}...\n"
            title += f"Slot: {G.graph.get('slot', 'N/A')} | "
            title += f"Nodes: {G.number_of_nodes()} | "
            title += f"Edges: {G.number_of_edges()} | "
            title += f"Transfers: {G.graph.get('num_transfers', 0)} | "
            title += f"Swaps: {swap_count}"

        ax.set_title(title, fontsize=12, fontweight='bold', pad=20)
        ax.axis('off')

        # Build legend handles manually: dots for node types, arrows for edge types
        legend_handles = []
        for node_type, color in self.NODE_COLORS.items():
            if node_type in present_node_types:
                legend_handles.append(Line2D([0], [0], marker='o', linestyle='',
                                             markersize=10, markerfacecolor=color,
                                             markeredgecolor='#212121', markeredgewidth=1.2,
                                             label=f"node: {node_type}"))
        for edge_type, color in self.EDGE_COLORS.items():
            if edge_type in ('default', 'touches') or edge_type not in present_edge_types:
                continue
            legend_handles.append(Line2D([0, 1], [0, 0], color=color, linewidth=2,
                                         linestyle=self.EDGE_STYLES[edge_type],
                                         marker='>', markersize=8,
                                         markerfacecolor=color, markeredgecolor=color,
                                         label=f"edge: {edge_type}"))

        # touches_* edges share one colour, so they get a single grouped legend entry
        if any(et and et.startswith('touches_') for et in present_edge_types):
            color = self.EDGE_COLORS['touches']
            legend_handles.append(Line2D([0, 1], [0, 0], color=color, linewidth=2,
                                         linestyle=self.EDGE_STYLES['touches'],
                                         marker='>', markersize=8,
                                         markerfacecolor=color, markeredgecolor=color,
                                         label="edge: touches_*"))


        if legend_handles:
            ax.legend(handles=legend_handles, loc='upper left', fontsize=10,
                      title='node / edge types', title_fontsize=11)

        plt.tight_layout()

        # Save or show
        if output_path:
            output_file = Path(output_path)
            output_file.parent.mkdir(parents=True, exist_ok=True)
            plt.savefig(output_file, dpi=150, bbox_inches='tight')
            logger.info(f"Graph saved to: {output_file}")
        else:
            plt.show()

        plt.close()

    def _edge_color(self, edge_type: str) -> str:
        """Resolve drawing color for an edge type (supports dynamic touches_* types)"""
        if edge_type in self.EDGE_COLORS:
            return self.EDGE_COLORS[edge_type]
        if edge_type and edge_type.startswith('touches_'):
            return self.EDGE_COLORS['touches']
        return self.EDGE_COLORS['default']

    def _edge_style(self, edge_type: str):
        """Resolve line style for an edge type (supports dynamic touches_* types)"""
        if edge_type in self.EDGE_STYLES:
            return self.EDGE_STYLES[edge_type]
        if edge_type and edge_type.startswith('touches_'):
            return self.EDGE_STYLES['touches']
        return self.EDGE_STYLES['default']

    @staticmethod
    def _node_label(node: Any, data: Dict[str, Any]) -> str:
        """Node display label (swap nodes show buy/sell/swap + DEX program name)"""
        if data.get('node_type') == 'swap':
            kind = data.get('swap_kind', 'swap')
            program_name = data.get('program_name')
            return f"{kind}\n{program_name}" if program_name else kind
        label = data.get('label')
        return label if label else str(node)[:8] + '...'

    def _hierarchical_layout(self, G: nx.MultiDiGraph) -> Dict[Any, tuple]:
        """Create hierarchical layout based on node types"""
        # Group nodes by type
        layers = {
            'transaction': [],
            'swap': [],
            'wallet': [],
            'program': [],
            'token_account': [],
            'mint': []
        }

        for node, data in G.nodes(data=True):
            node_type = data.get('node_type', 'unknown')
            if node_type in layers:
                layers[node_type].append(node)
            else:
                # Put unknown types with wallets
                layers['wallet'].append(node)

        pos = {}
        y_positions = {
            'transaction': 6,
            'swap': 5,
            'wallet': 4,
            'program': 3,
            'token_account': 2,
            'mint': 1
        }

        for node_type, nodes in layers.items():
            if not nodes:
                continue
            y = y_positions.get(node_type, 0)
            x_spacing = 2.0 / (len(nodes) + 1)
            for i, node in enumerate(nodes):
                x = (i + 1) * x_spacing - 1.0
                pos[node] = (x, y)

        return pos

    def print_graph_summary(self, G: nx.MultiDiGraph) -> None:
        """Print text summary of graph"""
        graph_type = G.graph.get('graph_type', 'single_transaction')

        print("\n" + "="*60)
        print("TRANSACTION GRAPH SUMMARY")
        print("="*60)

        if graph_type == 'slot_merged':
            print(f"\nGraph Type: {graph_type}")
            print(f"Slot: {G.graph.get('slot', 'N/A')}")
            print(f"Transactions: {G.graph.get('num_transactions_valid', 0)}/"
                  f"{G.graph.get('num_transactions_total', 0)} valid")
        else:
            print(f"\nTransaction: {G.graph.get('signature', 'unknown')}")
            print(f"Slot: {G.graph.get('slot', 'N/A')}")
            print(f"Success: {G.graph.get('success', False)}")
            print(f"Fee: {G.graph.get('fee', 0)} lamports")

        print(f"\nGraph Statistics:")
        print(f"  Nodes: {G.number_of_nodes()}")
        print(f"  Edges: {G.number_of_edges()}")

        # Node type breakdown
        node_types = {}
        for _, data in G.nodes(data=True):
            node_type = data.get('node_type', 'unknown')
            node_types[node_type] = node_types.get(node_type, 0) + 1

        print(f"\nNode Types:")
        for node_type, count in sorted(node_types.items()):
            print(f"  {node_type}: {count}")

        # Edge type breakdown
        edge_types = {}
        for u, v, _, data in G.edges(keys=True, data=True):
            edge_type = data.get('edge_type', 'unknown')
            edge_types[edge_type] = edge_types.get(edge_type, 0) + 1

        print(f"\nEdge Types:")
        for edge_type, count in sorted(edge_types.items()):
            print(f"  {edge_type}: {count}")

        # Swap event details
        swap_nodes = [(n, d) for n, d in G.nodes(data=True)
                      if d.get('node_type') == 'swap']
        if swap_nodes:
            swap_nodes.sort(key=lambda x: (x[1].get('outer_index', 0),
                                           x[1].get('inner_index', -1)))
            print(f"\nSwap Events:")
            for i, (_, data) in enumerate(swap_nodes, 1):
                kind = data.get('swap_kind', 'swap')
                program = data.get('program_name') or str(data.get('program_id', ''))[:8]
                ix = f"{data.get('outer_index', '?')}"
                if data.get('inner_index', -1) not in (-1, None):
                    ix += f".{data['inner_index']}"
                print(f"  {i}. {kind} via {program} @ ix {ix} "
                      f"(token_volume: {data.get('token_volume', 0)}, "
                      f"sol_volume: {data.get('sol_volume', 0)} lamports, "
                      f"transfers: {data.get('num_transfers', 0)}/"
                      f"{data.get('num_sol_transfers', 0)})")

        # Transfer details
        print(f"\nToken Transfers:")
        transfer_count = 0
        for u, v, _, data in G.edges(keys=True, data=True):
            if data.get('edge_type') == 'transfer':
                transfer_count += 1
                source = G.nodes[u]['address']
                dest = G.nodes[v]['address']
                amount = data.get('amount', '0')
                decimals = data.get('decimals', 'unknown')
                print(f"  {transfer_count}. {source[:8]}... → {dest[:8]}... "
                      f"(amount: {amount}, decimals: {decimals})")

        print("="*60 + "\n")
