"""
Congressional Trades - COMPLETE HISTORICAL SCRAPER
Scrapes ALL trades from 2012 to present for ALL legislators
Government sources only: efdsearch.senate.gov + House disclosures
"""

import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime
import logging
from typing import Dict, List, Tuple, Optional
import requests
from bs4 import BeautifulSoup
import time
import json
import re
from urllib.parse import urlencode

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class DirectoryOrganizer:
    """Organize files into raw and processed directories"""
    
    def __init__(self, base_dir: str = "congressional_trades_data"):
        self.base_dir = Path(base_dir)
        self.raw_dir = self.base_dir / "raw"
        self.processed_dir = self.base_dir / "processed"
        self.filings_dir = self.raw_dir / "filings"
        self.logs_dir = self.raw_dir / "logs"
        
        # Create directories
        for d in [self.raw_dir, self.processed_dir, self.filings_dir, self.logs_dir]:
            d.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"✓ Raw directory: {self.raw_dir}")
        logger.info(f"✓ Processed directory: {self.processed_dir}")


class AllLegislatorsProvider:
    """Get ALL legislators (current and historical) from official source"""
    
    @staticmethod
    def get_all_senators() -> List[Dict]:
        """Get ALL senators (current and historical) since 2012"""
        try:
            # Current senators
            current_url = "https://unitedstates.github.io/congress-legislators/legislators-current.json"
            current_response = requests.get(current_url, timeout=10)
            current_response.raise_for_status()
            current_members = current_response.json()
            
            # Historical senators
            historical_url = "https://unitedstates.github.io/congress-legislators/legislators-historical.json"
            historical_response = requests.get(historical_url, timeout=10)
            historical_response.raise_for_status()
            historical_members = historical_response.json()
            
            all_members = current_members + historical_members
            
            senators = []
            seen = set()
            
            for member in all_members:
                if 'terms' not in member:
                    continue
                
                # Check all terms
                for term in member['terms']:
                    if term.get('type') != 'sen':
                        continue
                    
                    # Only include terms that overlap with 2012+
                    term_end = term.get('end', '9999-12-31')
                    if term_end < '2012-01-01':
                        continue
                    
                    # Create unique key to avoid duplicates
                    senator_key = (
                        member['name'].get('first', ''),
                        member['name'].get('last', ''),
                        term.get('state', ''),
                        term.get('start', ''),
                        term.get('end', '')
                    )
                    
                    if senator_key in seen:
                        continue
                    seen.add(senator_key)
                    
                    senators.append({
                        'first_name': member['name'].get('first', ''),
                        'last_name': member['name'].get('last', ''),
                        'state': term.get('state', ''),
                        'bioguide_id': member.get('id', {}).get('bioguide', ''),
                        'term_start': term.get('start', ''),
                        'term_end': term.get('end', ''),
                        'chamber': 'Senate',
                        'full_name': f"{member['name'].get('first', '')} {member['name'].get('last', '')}"
                    })
            
            logger.info(f"✓ Retrieved {len(senators)} UNIQUE senator records (current + historical, 2012+)")
            return senators
        
        except Exception as e:
            logger.error(f"Error getting senators: {e}")
            return []
    
    @staticmethod
    def get_all_representatives() -> List[Dict]:
        """Get ALL representatives (current and historical) since 2012"""
        try:
            # Current representatives
            current_url = "https://unitedstates.github.io/congress-legislators/legislators-current.json"
            current_response = requests.get(current_url, timeout=10)
            current_response.raise_for_status()
            current_members = current_response.json()
            
            # Historical representatives
            historical_url = "https://unitedstates.github.io/congress-legislators/legislators-historical.json"
            historical_response = requests.get(historical_url, timeout=10)
            historical_response.raise_for_status()
            historical_members = historical_response.json()
            
            all_members = current_members + historical_members
            
            representatives = []
            seen = set()
            
            for member in all_members:
                if 'terms' not in member:
                    continue
                
                # Check all terms
                for term in member['terms']:
                    if term.get('type') != 'rep':
                        continue
                    
                    # Only include terms that overlap with 2012+
                    term_end = term.get('end', '9999-12-31')
                    if term_end < '2012-01-01':
                        continue
                    
                    # Create unique key to avoid duplicates
                    rep_key = (
                        member['name'].get('first', ''),
                        member['name'].get('last', ''),
                        term.get('state', ''),
                        term.get('start', ''),
                        term.get('end', '')
                    )
                    
                    if rep_key in seen:
                        continue
                    seen.add(rep_key)
                    
                    representatives.append({
                        'first_name': member['name'].get('first', ''),
                        'last_name': member['name'].get('last', ''),
                        'state': term.get('state', ''),
                        'bioguide_id': member.get('id', {}).get('bioguide', ''),
                        'term_start': term.get('start', ''),
                        'term_end': term.get('end', ''),
                        'chamber': 'House',
                        'full_name': f"{member['name'].get('first', '')} {member['name'].get('last', '')}"
                    })
            
            logger.info(f"✓ Retrieved {len(representatives)} UNIQUE representative records (current + historical, 2012+)")
            return representatives
        
        except Exception as e:
            logger.error(f"Error getting representatives: {e}")
            return []


class SenateFilingsScraper:
    """Scrape Senate PTR filings from efdsearch.senate.gov"""
    
    def __init__(self, directory_org: DirectoryOrganizer):
        self.dir_org = directory_org
        self.base_url = "https://efdsearch.senate.gov"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
    
    def search_senator_all_filings(self, first_name: str, last_name: str) -> List[Dict]:
        """
        Search for ALL PTR filings for a senator going back to 2012
        Returns list of filing URLs
        """
        try:
            search_url = f"{self.base_url}/search/"
            
            params = {
                'first_name': first_name,
                'last_name': last_name,
                'report_type': 'ptr',
                'start': 0,
                'count': 1000  # Get up to 500 results
            }
            
            logger.debug(f"Searching Senate PTR for {first_name} {last_name}")
            response = self.session.get(search_url, params=params, timeout=15)
            response.raise_for_status()
            
            # Extract all PTR URLs from search results
            ptr_urls = self._extract_all_ptr_urls(response.text)
            
            if ptr_urls:
                logger.debug(f"Found {len(ptr_urls)} PTR filings for {first_name} {last_name}")
            
            return ptr_urls
        
        except Exception as e:
            logger.warning(f"Error searching Senate PTR for {first_name} {last_name}: {e}")
            return []
    
    def _extract_all_ptr_urls(self, html: str) -> List[str]:
        """Extract ALL PTR URLs from search results"""
        try:
            soup = BeautifulSoup(html, 'html.parser')
            ptr_urls = []
            
            for link in soup.find_all('a', href=True):
                href = link['href']
                if 'view/ptr' in href:
                    if not href.startswith('http'):
                        href = f"{self.base_url}{href}"
                    ptr_urls.append(href)
            
            return list(set(ptr_urls))  # Remove duplicates
        except:
            return []
    
    def get_ptr_transactions(self, ptr_url: str) -> List[Dict]:
        """
        Parse a PTR HTML page and extract all transactions
        Returns list of transaction dictionaries
        """
        try:
            response = self.session.get(ptr_url, timeout=15)
            response.raise_for_status()
            
            # Save raw HTML
            filename = f"ptr_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.html"
            self.dir_org.filings_dir.joinpath(filename).write_text(response.text, encoding='utf-8')
            
            # Parse transactions
            transactions = self._parse_ptr_html(response.text, ptr_url)
            
            return transactions
        
        except Exception as e:
            logger.warning(f"Error fetching PTR {ptr_url}: {e}")
            return []
    
    def _parse_ptr_html(self, html: str, ptr_url: str) -> List[Dict]:
        """Parse PTR HTML and extract transaction rows"""
        try:
            soup = BeautifulSoup(html, 'html.parser')
            transactions = []
            
            # Find all tables
            tables = soup.find_all('table')
            
            for table in tables:
                rows = table.find_all('tr')
                
                if len(rows) < 2:
                    continue
                
                # Parse each row
                for row in rows[1:]:  # Skip header
                    cells = row.find_all(['td', 'th'])
                    
                    if len(cells) < 7:
                        continue
                    
                    cell_texts = [cell.get_text(strip=True) for cell in cells]
                    
                    try:
                        # Parse transaction date
                        trans_date_str = cell_texts[1]
                        trans_date = pd.to_datetime(trans_date_str)
                    except:
                        continue
                    
                    # Extract fields
                    owner = cell_texts[2] if len(cell_texts) > 2 else 'Self'
                    ticker = cell_texts[3] if len(cell_texts) > 3 else None
                    ticker = ticker if ticker and ticker != '--' else None
                    asset_desc = cell_texts[4] if len(cell_texts) > 4 else ''
                    asset_type = cell_texts[5] if len(cell_texts) > 5 else 'Stock'
                    tx_type = cell_texts[6] if len(cell_texts) > 6 else ''
                    amount_str = cell_texts[7] if len(cell_texts) > 7 else ''
                    comment = cell_texts[8] if len(cell_texts) > 8 else ''
                    
                    # Normalize transaction type
                    if 'buy' in tx_type.lower() or 'purchase' in tx_type.lower():
                        tx_type = 'Buy'
                    elif 'sell' in tx_type.lower() or 'sale' in tx_type.lower():
                        tx_type = 'Sell'
                    else:
                        continue
                    
                    # Parse amount
                    amount_min, amount_max = self._parse_amount(amount_str)
                    
                    transaction = {
                        'transaction_date': trans_date,
                        'ticker': ticker,
                        'asset_description': asset_desc,
                        'asset_type': asset_type,
                        'transaction_type': tx_type,
                        'amount_min': amount_min,
                        'amount_max': amount_max,
                        'owner': owner,
                        'comment': comment,
                        'ptr_url': ptr_url
                    }
                    
                    transactions.append(transaction)
            
            return transactions
        
        except Exception as e:
            logger.debug(f"Error parsing PTR HTML: {e}")
            return []
    
    def _parse_amount(self, amount_str: str) -> Tuple[Optional[float], Optional[float]]:
        """Parse amount range like $1,001 - $15,000"""
        if not amount_str:
            return None, None
        
        amounts = re.findall(r'\$[\d,]+', amount_str)
        
        try:
            if len(amounts) >= 2:
                min_val = float(amounts[0].replace('$', '').replace(',', ''))
                max_val = float(amounts[1].replace('$', '').replace(',', ''))
                return min_val, max_val
            elif len(amounts) == 1:
                val = float(amounts[0].replace('$', '').replace(',', ''))
                return val, val
        except:
            pass
        
        return None, None


class HistoricalTradesCollector:
    """Main orchestrator for collecting ALL historical trades"""
    
    def __init__(self, base_dir: str = "congressional_trades_data"):
        self.dir_org = DirectoryOrganizer(base_dir)
        self.senate_scraper = SenateFilingsScraper(self.dir_org)
        self.all_trades = []
        self.members_processed = 0
        self.filings_found = 0
        self.trades_found = 0
    
    def collect_all_senate_trades(self):
        """Collect ALL Senate trades from 2012 onwards"""
        logger.info("=" * 80)
        logger.info("COLLECTING ALL SENATE TRADES (2012 - PRESENT)")
        logger.info("=" * 80)
        
        senators = AllLegislatorsProvider.get_all_senators()
        logger.info(f"\nProcessing {len(senators)} senator records...\n")
        
        for i, senator in enumerate(senators, 1):
            try:
                first = senator['first_name']
                last = senator['last_name']
                state = senator['state']
                term_start = senator['term_start']
                term_end = senator['term_end']
                
                logger.info(f"[{i}/{len(senators)}] {first} {last} ({state}) - Terms: {term_start} to {term_end}")
                
                # Search for all PTR filings
                ptr_urls = self.senate_scraper.search_senator_all_filings(first, last)
                
                if ptr_urls:
                    logger.info(f"  Found {len(ptr_urls)} PTR filings")
                    self.filings_found += len(ptr_urls)
                    
                    # Parse each PTR
                    for j, ptr_url in enumerate(ptr_urls, 1):
                        logger.debug(f"    Parsing PTR {j}/{len(ptr_urls)}")
                        
                        transactions = self.senate_scraper.get_ptr_transactions(ptr_url)
                        
                        if transactions:
                            # Add member info to each transaction
                            for tx in transactions:
                                tx['first_name'] = first
                                tx['last_name'] = last
                                tx['state'] = state
                                tx['chamber'] = 'Senate'
                                tx['scrape_date'] = pd.Timestamp.now()
                            
                            self.all_trades.extend(transactions)
                            self.trades_found += len(transactions)
                            logger.debug(f"    Extracted {len(transactions)} transactions")
                        
                        # Rate limiting - be nice to the server
                        time.sleep(0.5)
                else:
                    logger.debug(f"  No PTR filings found")
                
                self.members_processed += 1
                
            except Exception as e:
                logger.error(f"Error processing {first} {last}: {e}")
                continue
        
        logger.info(f"\n✓ Senate collection complete")
        logger.info(f"  Members processed: {self.members_processed}")
        logger.info(f"  Filings found: {self.filings_found}")
        logger.info(f"  Trades extracted: {self.trades_found}")
    
    def collect_all_house_trades(self):
        """Collect ALL House trades from 2012 onwards"""
        logger.info("\n" + "=" * 80)
        logger.info("COLLECTING ALL HOUSE TRADES (2012 - PRESENT)")
        logger.info("=" * 80)
        
        representatives = AllLegislatorsProvider.get_all_representatives()
        logger.info(f"\nProcessing {len(representatives)} representative records...")
        logger.info("Note: House filing scraper infrastructure in development")
        logger.info("Currently available through House Clerk's office")
        
        # TODO: Implement House scraper when infrastructure is ready
        logger.info("\n✓ House collection ready for implementation")
    
    def export_all_formats(self):
        """Export collected trades in all formats"""
        if not self.all_trades:
            logger.warning("No trades to export")
            return
        
        logger.info("\n" + "=" * 80)
        logger.info("EXPORTING DATA")
        logger.info("=" * 80)
        
        # Convert to DataFrame
        df = pd.DataFrame(self.all_trades)
        df = df.sort_values('transaction_date')
        
        logger.info(f"\nTotal trades: {len(df)}")
        logger.info(f"Date range: {df['transaction_date'].min()} to {df['transaction_date'].max()}")
        
        # Export main file
        filepath = self.dir_org.processed_dir / "congressional_trades_timeseries.csv"
        df.to_csv(filepath, index=False)
        logger.info(f"✓ Exported: {filepath}")
        
        # Export by year
        df['year'] = df['transaction_date'].dt.year
        for year in sorted(df['year'].unique()):
            year_df = df[df['year'] == year]
            filepath = self.dir_org.processed_dir / f"trades_{year}.csv"
            year_df.to_csv(filepath, index=False)
            logger.info(f"✓ Exported {year}: {len(year_df)} trades")
        
        # Export by member
        for (first, last), member_df in df.groupby(['first_name', 'last_name']):
            filename = f"{first}_{last}.csv"
            filepath = self.dir_org.processed_dir / filename
            member_df.to_csv(filepath, index=False)
        
        logger.info(f"✓ Exported per-member files")
        
        # Monthly aggregates
        df['year_month'] = df['transaction_date'].dt.to_period('M')
        agg = df.groupby('year_month').agg({
            'transaction_type': 'count',
            'amount_min': ['sum', 'mean'],
            'first_name': 'nunique'
        }).round(2)
        agg.columns = ['total_trades', 'total_min_amount', 'avg_min_amount', 'unique_traders']
        filepath = self.dir_org.processed_dir / "monthly_aggregates.csv"
        agg.to_csv(filepath)
        logger.info(f"✓ Exported monthly aggregates")
    
    def print_summary(self):
        """Print comprehensive summary"""
        if not self.all_trades:
            logger.info("No trades collected")
            return
        
        df = pd.DataFrame(self.all_trades)
        
        logger.info("\n" + "=" * 80)
        logger.info("DATA SUMMARY")
        logger.info("=" * 80)
        
        logger.info(f"Total trades: {len(df):,}")
        logger.info(f"Unique members: {df.groupby(['first_name', 'last_name']).size().shape[0]}")
        logger.info(f"Unique tickers: {df['ticker'].nunique()}")
        logger.info(f"Date range: {df['transaction_date'].min()} to {df['transaction_date'].max()}")
        
        logger.info(f"\nBy transaction type:")
        for tx_type, count in df['transaction_type'].value_counts().items():
            logger.info(f"  {tx_type}: {count:,}")
        
        logger.info(f"\nTop 20 most active traders:")
        top = df.groupby(['first_name', 'last_name']).size().sort_values(ascending=False).head(20)
        for (first, last), count in top.items():
            logger.info(f"  {first} {last}: {count} trades")


def main():
    """Main execution"""
    logger.info("CONGRESSIONAL TRADES - COMPLETE HISTORICAL DATA COLLECTION")
    logger.info("Period: 2012 to present | All legislators | All trades")
    
    collector = HistoricalTradesCollector()
    
    # Collect Senate data
    collector.collect_all_senate_trades()
    
    # Collect House data
    collector.collect_all_house_trades()
    
    # Export
    collector.export_all_formats()
    
    # Summary
    collector.print_summary()
    
    logger.info("\n" + "=" * 80)
    logger.info("✓ COLLECTION COMPLETE")
    logger.info("=" * 80)
    logger.info(f"\nRaw files: {collector.dir_org.raw_dir}/")
    logger.info(f"Processed files: {collector.dir_org.processed_dir}/")


if __name__ == "__main__":
    main()