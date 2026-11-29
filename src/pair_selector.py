import pandas as pd

# Robust import handling for direct script execution vs package module execution
try:
    from src.clustering import AssetClusterer
    from src.cointegration import CointegrationTester
    from src.multiple_testing import MultipleTestingCorrector
except ImportError:
    from clustering import AssetClusterer
    from cointegration import CointegrationTester
    from multiple_testing import MultipleTestingCorrector

class PairSelector:
    """
    Executes point-in-time pair selection with clustering, cointegration, 
    multiple testing correction, and half-life/Hurst filters.
    """
    def __init__(
        self,
        parquet_path: str = "data/cleaned_prices.parquet",
        lookback_days: int = 252,
        fdr_q: float = 0.05,
        min_half_life_days: float = 1.0,
        max_half_life_days: float = 60.0,
        max_hurst: float = 0.5,
        pca_components: int = 5,
        cluster_distance_threshold: float = 1.5,
    ):
        self.price_df = pd.read_parquet(parquet_path)
        self.lookback_days = lookback_days
        self.fdr_q = fdr_q
        self.min_half_life_days = min_half_life_days
        self.max_half_life_days = max_half_life_days
        self.max_hurst = max_hurst
        self.clusterer = AssetClusterer(
            n_components=pca_components,
            distance_threshold=cluster_distance_threshold,
        )
        self.coint_tester = CointegrationTester()
        self.fdr_corrector = MultipleTestingCorrector()
        self.candidate_count = 0

    def select_pairs(self, date_str: str, use_clustering: bool = True) -> pd.DataFrame:
        """
        Returns a ranked list of verified trading pairs using only data strictly before date_str.
        """
        target_date = pd.to_datetime(date_str)
        historical_slice = self.price_df.loc[:target_date].tail(self.lookback_days)
        
        if len(historical_slice) < 60:
            raise ValueError(f"Insufficient history prior to {date_str} for robust pair selection.")

        print(f"\n--- Running Pair Selection for {date_str} (Clustering: {use_clustering}) ---")
        
        # Step 1: Asset Clustering (or all pairs if disabled)
        candidate_pairs = []
        if use_clustering:
            clusters = self.clusterer.cluster_assets(self.price_df, date_str)
            for cid, tickers in clusters.items():
                if len(tickers) >= 2:
                    for i in range(len(tickers)):
                        for j in range(i + 1, len(tickers)):
                            candidate_pairs.append((tickers[i], tickers[j]))
        else:
            tickers = list(historical_slice.columns)
            for i in range(len(tickers)):
                for j in range(i + 1, len(tickers)):
                    candidate_pairs.append((tickers[i], tickers[j]))

        self.candidate_count = len(candidate_pairs)
        print(f"Step 1: Generated {len(candidate_pairs)} candidate pairs.")

        # Step 2: Cointegration testing & raw metrics
        raw_results = []
        for t1, t2 in candidate_pairs:
            p1 = historical_slice[t1]
            p2 = historical_slice[t2]
            try:
                hr, p_val = self.coint_tester.engle_granger(p1, p2)
                spread = p1 - hr * p2
                hl = self.coint_tester.calculate_half_life(spread)
                hurst = self.coint_tester.calculate_hurst(spread)
                
                raw_results.append({
                    'ticker_a': t1,
                    'ticker_b': t2,
                    'hedge_ratio': hr,
                    'p_value': p_val,
                    'half_life': hl,
                    'hurst': hurst,
                    'spread': spread
                })
            except Exception:
                continue

        print(f"Step 2: Tested {len(raw_results)} pairs successfully.")
        if not raw_results:
            return pd.DataFrame()

        # Step 3: Multiple Testing Correction (Benjamini-Hochberg FDR)
        p_values = [r['p_value'] for r in raw_results]
        accepted_mask = self.fdr_corrector.benjamini_hochberg(p_values, q=self.fdr_q)
        
        fdr_survivors = [res for res, accepted in zip(raw_results, accepted_mask) if accepted]
        print(f"Step 3: {len(fdr_survivors)} pairs survived Benjamini-Hochberg FDR correction.")

        # Step 4: OU Half-Life & Hurst Filters (0 < Half-life < 60 days, Hurst < 0.5)
        final_pairs = []
        for res in fdr_survivors:
            if (
                self.min_half_life_days <= res['half_life'] <= self.max_half_life_days
                and res['hurst'] < self.max_hurst
            ):
                final_pairs.append(res)

        print(f"Step 4: {len(final_pairs)} pairs passed Half-Life & Hurst filters.")

        df_final = pd.DataFrame(final_pairs)
        if not df_final.empty:
            df_final = df_final.sort_values(by='half_life').reset_index(drop=True)
            
        return df_final

if __name__ == "__main__":
    selector = PairSelector()
    test_date = selector.price_df.index[1200].strftime('%Y-%m-%d')
    
    # Compare with and without clustering
    pairs_with_clustering = selector.select_pairs(test_date, use_clustering=True)
    pairs_without_clustering = selector.select_pairs(test_date, use_clustering=False)
    
    print("\n==========================================")
    print("          SELECTION COMPARISON            ")
    print("==========================================")
    print(f"Pairs selected WITH clustering:    {len(pairs_with_clustering)}")
    print(f"Pairs selected WITHOUT clustering: {len(pairs_without_clustering)}")
    if not pairs_with_clustering.empty:
        print("\nTop 3 Ranked Pairs (with clustering):")
        print(pairs_with_clustering[['ticker_a', 'ticker_b', 'p_value', 'half_life', 'hurst']].head(3))
    print("==========================================")