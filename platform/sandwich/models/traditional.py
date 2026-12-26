"""
Traditional ML models for sandwich attack detection.

Supports:
- Random Forest
- XGBoost
- LightGBM
- Logistic Regression
- SVM

These models work on feature vectors extracted from graph structure.
"""

import numpy as np
import torch
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.svm import SVC
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score
import json
from pathlib import Path

from sandwich.graphs.converter import GraphConverter

try:
    import xgboost as xgb
    HAS_XGB = True
except ImportError:
    HAS_XGB = False

try:
    import lightgbm as lgb
    HAS_LGB = True
except ImportError:
    HAS_LGB = False


# Per-dimension names matching graph_converter's transaction features
TX_DIM_NAMES = [
    'fee_log',
    'position_in_slot',
    'num_transfers',
    'num_token_transfers',
    'num_sol_transfers',
    'num_instructions',
    'num_swaps',
    'num_unique_mints',
    'num_initiated_programs',
    'success',
    'signer_tx_count',
    'signer_prev_gap',
    'signer_next_gap',
    'mint_tx_count',
]

# Transactions features must not encode the label. This set is kept as a
# regression guard: if any of these names reappear, the feature leaks the target.
TX_LEAKY_DIMS = {'is_sandwich', 'role_frontrun', 'role_victim', 'role_backrun'}


class GraphFeatureExtractor:
    """Extract features from PyG heterogeneous graphs for traditional ML."""

    @staticmethod
    def get_graph_feature_names(data):
        """
        Build human-readable names aligned with extract_graph_features().

        Args:
            data: One PyG HeteroData sample (used only to know the tx feature dim)

        Returns:
            List[str] of the same length as extract_graph_features()[0]
        """
        names = ['num_transactions', 'num_swaps', 'num_wallets', 'num_token_accounts',
                 'num_programs', 'num_mints', 'total_edges']

        has_tx = 'transaction' in data.node_types and data['transaction'].x is not None
        if has_tx:
            tx_dim = data['transaction'].x.shape[1]
            names.extend([
                'num_transactions(tx)',
                'tx_feat_global_mean',
                'tx_feat_global_std',
                'tx_feat_global_min',
                'tx_feat_global_max',
            ])
            for i in range(min(5, tx_dim)):
                base = TX_DIM_NAMES[i] if i < len(TX_DIM_NAMES) else f'tx_dim{i}'
                names.extend([f'tx.{base}.mean', f'tx.{base}.std'])
        else:
            names.extend([f'tx_feat_{i}' for i in range(15)])

        names.extend(['num_swaps(s)', 'swap_feat_mean', 'swap_feat_std'])
        names.extend(['num_wallets(w)', 'wallet_feat_mean', 'wallet_feat_std'])
        names.extend(['num_token_accounts(ta)', 'token_account_feat_mean', 'token_account_feat_std'])
        names.extend(['num_programs(prog)', 'prog_feat_mean', 'prog_feat_std'])
        names.extend(['num_mints(m)', 'mint_feat_mean', 'mint_feat_std'])
        names.extend([f'edges.{s}_{t}_{d}' for s, t, d in GraphConverter.EDGE_TYPES])

        return names

    @staticmethod
    def extract_graph_features(data):
        """
        Extract graph-level features.

        Returns:
            features: numpy array of shape (num_features,)
            graph_label: int (0 or 1)
        """
        features = []

        # Graph-level node counts
        num_transactions = data['transaction'].x.shape[0] if 'transaction' in data.node_types else 0
        num_swaps = data['swap'].x.shape[0] if 'swap' in data.node_types else 0
        num_wallets = data['wallet'].x.shape[0] if 'wallet' in data.node_types else 0
        num_token_accounts = data['token_account'].x.shape[0] if 'token_account' in data.node_types else 0
        num_programs = data['program'].x.shape[0] if 'program' in data.node_types else 0
        num_mints = data['mint'].x.shape[0] if 'mint' in data.node_types else 0

        features.extend([
            num_transactions, num_swaps, num_wallets, num_token_accounts,
            num_programs, num_mints,
        ])

        # Edge statistics
        total_edges = sum(data[et].edge_index.shape[1] for et in data.edge_types)
        features.append(total_edges)

        # Transaction node features (aggregate statistics)
        if 'transaction' in data.node_types and data['transaction'].x is not None:
            tx_features = data['transaction'].x
            features.extend([
                tx_features.shape[0],  # num transactions
                tx_features.mean().item(),
                tx_features.std().item(),
                tx_features.min().item(),
                tx_features.max().item(),
            ])

            # Per-dimension statistics (first few dimensions)
            for i in range(min(5, tx_features.shape[1])):
                features.extend([
                    tx_features[:, i].mean().item(),
                    tx_features[:, i].std().item(),
                ])
        else:
            features.extend([0] * 15)

        # Aggregate node features for the remaining node types
        for node_type in ['swap', 'wallet', 'token_account', 'program', 'mint']:
            if node_type in data.node_types and data[node_type].x is not None:
                node_feat = data[node_type].x
                features.extend([
                    node_feat.shape[0],
                    node_feat.mean().item(),
                    node_feat.std().item(),
                ])
            else:
                features.extend([0] * 3)

        # Edge type counts (fixed order from GraphConverter.EDGE_TYPES)
        edge_type_counts = {str(et): data[et].edge_index.shape[1] for et in data.edge_types}
        for et in GraphConverter.EDGE_TYPES:
            features.append(edge_type_counts.get(str(et), 0))

        # Graph label
        graph_label = int(data.has_sandwich) if hasattr(data, 'has_sandwich') else 0

        return np.array(features, dtype=np.float32), graph_label

    @staticmethod
    def extract_node_features(data):
        """
        Extract node-level features for transaction nodes.

        Returns:
            X_nodes: (N_tx, F) feature matrix for transaction nodes
            y_nodes: (N_tx,) node labels
            graph_id: graph identifier for grouping
        """
        if 'transaction' not in data.node_types:
            return None, None, None

        tx_node_features = data['transaction'].x  # (N_tx, F_tx)
        num_tx = tx_node_features.shape[0]

        # Build features for each transaction node
        X_nodes = []
        y_nodes = []

        for i in range(num_tx):
            node_feat = []

            # Node's own features
            node_feat.extend(tx_node_features[i].tolist())

            # Graph-level context (shared by all nodes in this graph)
            num_accounts = (
                (data['wallet'].x.shape[0] if 'wallet' in data.node_types else 0)
                + (data['token_account'].x.shape[0] if 'token_account' in data.node_types else 0)
            )
            num_programs = data['program'].x.shape[0] if 'program' in data.node_types else 0
            total_edges = sum(data[et].edge_index.shape[1] for et in data.edge_types)

            node_feat.extend([num_tx, num_accounts, num_programs, total_edges])

            # Node degree (number of edges connected to this node)
            node_degree = 0
            for et in data.edge_types:
                if et[0] == 'transaction':  # outgoing edges
                    edge_index = data[et].edge_index
                    node_degree += (edge_index[0] == i).sum().item()
                if et[2] == 'transaction':  # incoming edges
                    edge_index = data[et].edge_index
                    node_degree += (edge_index[1] == i).sum().item()

            node_feat.append(node_degree)

            X_nodes.append(node_feat)

            # Node label
            if hasattr(data['transaction'], 'y'):
                y_nodes.append(data['transaction'].y[i].item())
            else:
                y_nodes.append(-1)  # unlabeled

        X_nodes = np.array(X_nodes, dtype=np.float32)
        y_nodes = np.array(y_nodes, dtype=np.int64)

        return X_nodes, y_nodes, 0  # graph_id placeholder

    @staticmethod
    def extract_features(data):
        """Legacy method for backward compatibility."""
        graph_features, graph_label = GraphFeatureExtractor.extract_graph_features(data)
        node_features, node_labels, _ = GraphFeatureExtractor.extract_node_features(data)
        return graph_features, graph_label, node_labels.tolist() if node_labels is not None else []


def prepare_dataset(data_list, task='graph'):
    """
    Convert PyG dataset to feature matrices for traditional ML.

    Args:
        data_list: List of PyG Data objects
        task: 'graph' for graph-level classification, 'node' for node-level classification

    Returns:
        For task='graph':
            X: (N, F) feature matrix
            y_graph: (N,) graph labels
        For task='node':
            X: (N_nodes, F) feature matrix
            y_node: (N_nodes,) node labels
    """
    extractor = GraphFeatureExtractor()

    if task == 'graph':
        X = []
        y_graph = []

        for data in data_list:
            features, graph_label = extractor.extract_graph_features(data)
            X.append(features)
            y_graph.append(graph_label)

        X = np.array(X)
        y_graph = np.array(y_graph)

        return X, y_graph

    elif task == 'node':
        X = []
        y_node = []

        for data in data_list:
            node_features, node_labels, _ = extractor.extract_node_features(data)
            if node_features is not None:
                # Only include labeled nodes
                mask = node_labels != -1
                if mask.sum() > 0:
                    X.append(node_features[mask])
                    y_node.append(node_labels[mask])

        if len(X) == 0:
            return None, None

        X = np.vstack(X)
        y_node = np.concatenate(y_node)

        return X, y_node

    else:
        raise ValueError(f"Unknown task: {task}. Use 'graph' or 'node'.")


class TraditionalMLModel:
    """Wrapper for traditional ML models."""

    def __init__(self, model_type='random_forest', **kwargs):
        """
        Args:
            model_type: One of ['random_forest', 'xgboost', 'lightgbm', 'logistic', 'svm']
            **kwargs: Model-specific hyperparameters
        """
        self.model_type = model_type

        if model_type == 'random_forest':
            self.model = RandomForestClassifier(
                n_estimators=kwargs.get('n_estimators', 100),
                max_depth=kwargs.get('max_depth', 10),
                random_state=kwargs.get('random_state', 42),
                n_jobs=-1
            )

        elif model_type == 'xgboost':
            if not HAS_XGB:
                raise ImportError("xgboost not installed. Install with: pip install xgboost")
            self.model = xgb.XGBClassifier(
                n_estimators=kwargs.get('n_estimators', 100),
                max_depth=kwargs.get('max_depth', 6),
                learning_rate=kwargs.get('learning_rate', 0.1),
                random_state=kwargs.get('random_state', 42),
                use_label_encoder=False,
                eval_metric='logloss'
            )

        elif model_type == 'lightgbm':
            if not HAS_LGB:
                raise ImportError("lightgbm not installed. Install with: pip install lightgbm")
            self.model = lgb.LGBMClassifier(
                n_estimators=kwargs.get('n_estimators', 100),
                max_depth=kwargs.get('max_depth', 6),
                learning_rate=kwargs.get('learning_rate', 0.1),
                random_state=kwargs.get('random_state', 42),
                verbosity=-1
            )

        elif model_type == 'logistic':
            self.model = LogisticRegression(
                max_iter=kwargs.get('max_iter', 1000),
                random_state=kwargs.get('random_state', 42),
                n_jobs=-1
            )

        elif model_type == 'svm':
            self.model = SVC(
                C=kwargs.get('C', 1.0),
                kernel=kwargs.get('kernel', 'rbf'),
                random_state=kwargs.get('random_state', 42),
                probability=True
            )

        else:
            raise ValueError(f"Unknown model type: {model_type}")

    def fit(self, X_train, y_train):
        """Train the model."""
        self.model.fit(X_train, y_train)
        return self

    def predict(self, X):
        """Predict labels."""
        return self.model.predict(X)

    def predict_proba(self, X):
        """Predict probabilities."""
        if hasattr(self.model, 'predict_proba'):
            return self.model.predict_proba(X)
        else:
            # For models without predict_proba, return one-hot encoding
            preds = self.predict(X)
            proba = np.zeros((len(preds), 2))
            proba[np.arange(len(preds)), preds] = 1.0
            return proba

    def evaluate(self, X, y):
        """Evaluate the model."""
        y_pred = self.predict(X)

        metrics = {
            'accuracy': accuracy_score(y, y_pred),
            'precision': precision_score(y, y_pred, zero_division=0),
            'recall': recall_score(y, y_pred, zero_division=0),
            'f1': f1_score(y, y_pred, zero_division=0)
        }

        return metrics


def train_traditional_ml(
    model_type,
    train_data,
    test_data,
    output_dir,
    **model_kwargs
):
    """
    Train a traditional ML model on graph data.

    Args:
        model_type: Model type string
        train_data: List of PyG Data objects (training)
        test_data: List of PyG Data objects (testing)
        output_dir: Directory to save results
        **model_kwargs: Model-specific hyperparameters

    Returns:
        test_metrics: Dictionary of test metrics
    """
    import pickle

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n{'='*80}")
    print(f"Training {model_type.upper()}")
    print(f"{'='*80}\n")

    # Prepare datasets for BOTH graph-level and node-level tasks
    print("Extracting features from graphs...")

    # Graph-level classification
    X_train_graph, y_train_graph = prepare_dataset(train_data, task='graph')
    X_test_graph, y_test_graph = prepare_dataset(test_data, task='graph')

    print(f"Graph-level - Train: {X_train_graph.shape}, pos={y_train_graph.sum()}, neg={(1-y_train_graph).sum()}")
    print(f"Graph-level - Test:  {X_test_graph.shape}, pos={y_test_graph.sum()}, neg={(1-y_test_graph).sum()}")
    print(f"Graph feature dimension: {X_train_graph.shape[1]}")

    # Node-level classification
    X_train_node, y_train_node = prepare_dataset(train_data, task='node')
    X_test_node, y_test_node = prepare_dataset(test_data, task='node')

    if X_train_node is not None:
        print(f"\nNode-level - Train: {X_train_node.shape}, samples={len(y_train_node)}")
        print(f"Node-level - Test:  {X_test_node.shape}, samples={len(y_test_node)}")
        print(f"Node feature dimension: {X_train_node.shape[1]}")
        print(f"Node classes: {np.unique(y_train_node)}")
    else:
        print("\n⚠️  No labeled nodes found, skipping node-level task")

    # Train graph-level model
    print(f"\nTraining graph-level model ({model_type})...")
    model_graph = TraditionalMLModel(model_type, **model_kwargs)
    model_graph.fit(X_train_graph, y_train_graph)

    # Evaluate graph-level
    print("\nEvaluating graph-level...")
    train_metrics_graph = model_graph.evaluate(X_train_graph, y_train_graph)
    test_metrics_graph = model_graph.evaluate(X_test_graph, y_test_graph)

    print("\nGraph-level Train Results:")
    for k, v in train_metrics_graph.items():
        print(f"  {k}: {v:.3f}")

    print("\nGraph-level Test Results:")
    for k, v in test_metrics_graph.items():
        print(f"  {k}: {v:.3f}")

    # Train node-level model (if data available)
    test_metrics_node = None
    if X_train_node is not None:
        print(f"\nTraining node-level model ({model_type})...")
        model_node = TraditionalMLModel(model_type, **model_kwargs)
        model_node.fit(X_train_node, y_train_node)

        # Evaluate node-level (use macro averaging for multi-class)
        print("\nEvaluating node-level...")
        y_pred_train = model_node.predict(X_train_node)
        y_pred_test = model_node.predict(X_test_node)

        train_metrics_node = {
            'accuracy': accuracy_score(y_train_node, y_pred_train),
            'precision': precision_score(y_train_node, y_pred_train, average='macro', zero_division=0),
            'recall': recall_score(y_train_node, y_pred_train, average='macro', zero_division=0),
            'f1': f1_score(y_train_node, y_pred_train, average='macro', zero_division=0)
        }

        test_metrics_node = {
            'accuracy': accuracy_score(y_test_node, y_pred_test),
            'precision': precision_score(y_test_node, y_pred_test, average='macro', zero_division=0),
            'recall': recall_score(y_test_node, y_pred_test, average='macro', zero_division=0),
            'f1': f1_score(y_test_node, y_pred_test, average='macro', zero_division=0)
        }

        print("\nNode-level Train Results:")
        for k, v in train_metrics_node.items():
            print(f"  {k}: {v:.3f}")

        print("\nNode-level Test Results:")
        for k, v in test_metrics_node.items():
            print(f"  {k}: {v:.3f}")

        # Save node-level model
        with open(output_dir / 'model_node.pkl', 'wb') as f:
            pickle.dump(model_node, f)

    # Save graph-level model
    model_path = output_dir / 'model.pkl'
    with open(model_path, 'wb') as f:
        pickle.dump(model_graph, f)
    print(f"\nModels saved to {output_dir}/")

    # Save results
    results = {
        'model_type': model_type,
        'train_metrics_graph': train_metrics_graph,
        'test_metrics_graph': test_metrics_graph,
        'train_metrics_node': train_metrics_node,
        'test_metrics_node': test_metrics_node,
        'num_features_graph': int(X_train_graph.shape[1]),
        'num_features_node': int(X_train_node.shape[1]) if X_train_node is not None else 0,
        'train_size': int(X_train_graph.shape[0]),
        'test_size': int(X_test_graph.shape[0])
    }

    with open(output_dir / 'results.json', 'w') as f:
        json.dump(results, f, indent=2)

    # Format test_metrics to match GNN output format
    formatted_metrics = {
        'graph_acc': test_metrics_graph['accuracy'],
        'graph_precision': test_metrics_graph['precision'],
        'graph_recall': test_metrics_graph['recall'],
        'graph_f1': test_metrics_graph['f1'],
        'node_acc': test_metrics_node['accuracy'] if test_metrics_node else 0.0,
        'node_precision': test_metrics_node['precision'] if test_metrics_node else 0.0,
        'node_recall': test_metrics_node['recall'] if test_metrics_node else 0.0,
        'node_f1': test_metrics_node['f1'] if test_metrics_node else 0.0
    }

    with open(output_dir / 'test_results.json', 'w') as f:
        json.dump(formatted_metrics, f, indent=2)

    return formatted_metrics
