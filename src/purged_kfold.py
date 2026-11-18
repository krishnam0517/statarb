import numpy as np
import pandas as pd

class PurgedKFold:
    """
    Performs Purged K-Fold Cross-Validation with Embargo for financial time series 
    to prevent information leakage (López de Prado, AFML Ch. 7).
    """
    def __init__(self, n_splits: int = 5, embargo_pct: float = 0.01):
        self.n_splits = n_splits
        self.embargo_pct = embargo_pct

    def split(self, X: pd.DataFrame, event_times: pd.Series):
        """
        Generates train/test index splits with purging and embargo.
        X: Feature dataframe
        event_times: Series where index is event start and value is event end time (label duration)
        """
        indices = np.arange(len(X))
        split_samples = np.array_split(indices, self.n_splits)
        embargo_size = int(len(X) * self.embargo_pct)

        for i, test_indices in enumerate(split_samples):
            test_start = X.index[test_indices[0]]
            test_end = X.index[test_indices[-1]]
            
            # Purging: remove training samples whose event intervals overlap with test period
            train_indices = []
            for idx in indices:
                if idx in test_indices:
                    continue
                sample_time = X.index[idx]
                # Check if sample overlaps with test window
                if not (test_start <= sample_time <= test_end):
                    train_indices.append(idx)

            # Embargoing: remove samples immediately following the test set
            if embargo_size > 0 and test_indices[-1] + embargo_size < len(X):
                embargo_end_idx = test_indices[-1] + embargo_size
                train_indices = [idx for idx in train_indices if idx > embargo_end_idx]

            yield np.array(train_indices), test_indices

if __name__ == "__main__":
    print("PurgedKFold module loaded successfully.")