import pandas as pd
import numpy as np
from sklearn.decomposition import PCA
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import squareform

class AssetClusterer:
    """
    Performs PCA on historical returns and applies hierarchical clustering 
    to partition assets into sector-neutral or statistical buckets.
    """
    def __init__(self, n_components: int = 5, distance_threshold: float = 1.5):
        self.n_components = n_components
        self.distance_threshold = distance_threshold

    def cluster_assets(self, price_df: pd.DataFrame, cutoff_date: str) -> dict:
        """
        Clusters assets using data strictly up to cutoff_date to prevent lookahead bias.
        """
        # Slice historical data up to cutoff date
        historical_prices = price_df.loc[:cutoff_date].dropna(axis=1, how='any')
        returns = historical_prices.pct_change().dropna()
        
        if returns.empty or returns.shape[1] < 2:
            return {}

        # 1. PCA on returns
        pca = PCA(n_components=min(self.n_components, returns.shape[1]))
        pca_transformed = pca.fit_transform(returns.T) # Features x Components
        
        # 2. Compute correlation distance matrix on PCA features
        corr_matrix = pd.DataFrame(pca_transformed, index=returns.columns).T.corr().fillna(0)
        
        # Create writable copy to prevent read-only numpy buffer errors
        dist_vals = (1.0 - corr_matrix).to_numpy().copy()
        np.fill_diagonal(dist_vals, 0)
        
        # Ensure squareform distance
        dist_array = squareform(dist_vals, checks=False)
        
        # 3. Hierarchical clustering with Ward's linkage
        Z = linkage(dist_array, method='ward')
        clusters = fcluster(Z, t=self.distance_threshold, criterion='distance')
        
        # Map cluster ID to list of tickers
        cluster_dict = {}
        for ticker, cluster_id in zip(returns.columns, clusters):
            cluster_dict.setdefault(int(cluster_id), []).append(ticker)
            
        return cluster_dict

if __name__ == "__main__":
    prices = pd.read_parquet("data/cleaned_prices.parquet")
    clusterer = AssetClusterer()
    cutoff = prices.index[len(prices) // 2].strftime('%Y-%m-%d')
    groups = clusterer.cluster_assets(prices, cutoff)
    print(f"Generated {len(groups)} clusters using data up to {cutoff}.")