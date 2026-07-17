"""
Research Agent v1 — AB结合
===========================
Layer 1 (Rule Engine): 免费，每天扫，粗筛原始发现
Layer 2 (LLM): 智能，只处理粗筛结果，生成假设

数据源:
  - GitHub trending/search (量化/交易相关)
  - Arxiv (量化金融论文)
  - Reddit (r/algotrading, r/quant)
  - Twitter/X (量化KOL)
  - QuantConnect/Quantopian blogs

输出: Hypothesis Queue (标准化假设)
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import json, re
from datetime import datetime
from pathlib import Path

QUEUE_PATH = Path('D:/XNLH/quant/research/agent/hypothesis_queue.json')
REPORT_PATH = Path('D:/XNLH/quant/research/agent/DAILY_REPORT.md')


# ============================================================
# Layer 1: Rule Engine — 关键词粗筛
# ============================================================

KEYWORDS = {
    'alpha_signals': [
        'alpha signal', 'trading signal', 'predictive feature',
        'information coefficient', 'IC alpha', 'factor investing',
        'momentum factor', 'mean reversion', 'statistical arbitrage',
    ],
    'microstructure': [
        'order book imbalance', 'bid-ask spread', 'market microstructure',
        'order flow', 'trade imbalance', 'liquidity provision',
        'market making', 'price impact', 'execution algorithm',
    ],
    'crypto_specific': [
        'funding rate arbitrage', 'crypto alpha', 'perpetual futures',
        'liquidation cascade', 'open interest', 'whale detection',
        'on-chain analysis', 'DEX flow', 'MEV',
    ],
    'ml_trading': [
        'reinforcement learning trading', 'transformer time series',
        'LSTM stock', 'graph neural network finance',
        'attention mechanism financial', 'deep hedging',
    ],
    'risk_management': [
        'tail risk', 'volatility forecasting', 'VaR estimation',
        'drawdown control', 'position sizing', 'kelly criterion',
    ],
}

# GitHub search queries
GITHUB_QUERIES = [
    'crypto trading signal python',
    'orderbook imbalance strategy',
    'funding rate arbitrage',
    'perpetual futures alpha',
    'market microstructure python',
    'liquidation prediction crypto',
    'whale detection on-chain',
    'alpha factor crypto',
    'statistical arbitrage crypto',
    'momentum mean reversion combined',
]

# Subreddits to monitor
REDDIT_SUBS = [
    'algotrading',
    'quant',
    'CryptoCurrency',
    'cryptocurrency trading',
    'wallstreetbets',
]


def search_github(query, limit=5):
    """Search GitHub for repos/code matching query."""
    try:
        import requests
        url = 'https://api.github.com/search/repositories'
        params = {
            'q': query,
            'sort': 'updated',
            'per_page': limit,
        }
        headers = {'Accept': 'application/vnd.github.v3+json'}
        resp = requests.get(url, params=params, headers=headers, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            results = []
            for repo in data.get('items', []):
                results.append({
                    'source': 'github',
                    'title': repo['full_name'],
                    'description': repo.get('description', ''),
                    'url': repo['html_url'],
                    'stars': repo.get('stargazers_count', 0),
                    'updated': repo.get('updated_at', ''),
                    'query': query,
                })
            return results
    except Exception as e:
        pass
    return []


def search_arxiv(query, limit=5):
    """Search arxiv for recent papers."""
    try:
        import requests
        url = 'http://export.arxiv.org/api/query'
        params = {
            'search_query': f'all:{query}',
            'start': 0,
            'max_results': limit,
            'sortBy': 'lastUpdatedDate',
            'sortOrder': 'descending',
        }
        resp = requests.get(url, params=params, timeout=10)
        if resp.status_code == 200:
            # Simple XML parsing
            text = resp.text
            results = []
            entries = text.split('<entry>')[1:]
            for entry in entries:
                title_match = re.search(r'<title>(.*?)</title>', entry, re.DOTALL)
                summary_match = re.search(r'<summary>(.*?)</summary>', entry, re.DOTALL)
                link_match = re.search(r'<id>(.*?)</id>', entry)
                if title_match:
                    results.append({
                        'source': 'arxiv',
                        'title': title_match.group(1).strip(),
                        'description': summary_match.group(1).strip()[:200] if summary_match else '',
                        'url': link_match.group(1).strip() if link_match else '',
                        'query': query,
                    })
            return results
    except:
        pass
    return []


def search_reddit(subreddit, query, limit=5):
    """Search Reddit for posts."""
    try:
        import requests
        url = f'https://www.reddit.com/r/{subreddit}/search.json'
        params = {
            'q': query,
            'sort': 'new',
            'limit': limit,
            't': 'month',
        }
        headers = {'User-Agent': 'XNLH-ResearchAgent/1.0'}
        resp = requests.get(url, params=params, headers=headers, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            results = []
            for post in data.get('data', {}).get('children', []):
                d = post['data']
                results.append({
                    'source': f'reddit/r/{subreddit}',
                    'title': d.get('title', ''),
                    'description': d.get('selftext', '')[:200],
                    'url': f"https://reddit.com{d.get('permalink', '')}",
                    'score': d.get('score', 0),
                    'query': query,
                })
            return results
    except:
        pass
    return []


def run_layer1():
    """Layer 1: Rule-based search across all sources."""
    print('Layer 1: Rule Engine scanning...')
    all_findings = []

    # GitHub
    print('  GitHub...')
    for q in GITHUB_QUERIES:
        results = search_github(q, limit=3)
        all_findings.extend(results)

    # Arxiv
    print('  Arxiv...')
    for category in ['alpha_signals', 'microstructure', 'ml_trading']:
        for keyword in KEYWORDS[category][:3]:
            results = search_arxiv(keyword, limit=3)
            all_findings.extend(results)

    # Reddit
    print('  Reddit...')
    for sub in REDDIT_SUBS[:3]:
        for keyword in ['alpha signal', 'trading strategy', 'funding rate']:
            results = search_reddit(sub, keyword, limit=2)
            all_findings.extend(results)

    # Deduplicate by title
    seen = set()
    unique = []
    for f in all_findings:
        key = f['title'].lower().strip()
        if key not in seen and len(key) > 5:
            seen.add(key)
            unique.append(f)

    print(f'  Found {len(unique)} unique findings')
    return unique


# ============================================================
# Layer 2: LLM Filter — 智能筛选
# ============================================================

def llm_analyze_findings(findings, max_items=30):
    """
    Use LLM to analyze findings and generate hypotheses.
    If no API key available, use rule-based scoring instead.
    """
    # Try Claude API
    try:
        import anthropic
        client = anthropic.Anthropic()

        # Format findings for LLM
        findings_text = ''
        for i, f in enumerate(findings[:max_items], 1):
            findings_text += f'{i}. [{f["source"]}] {f["title"]}\n   {f.get("description", "")[:150]}\n\n'

        prompt = f'''You are a quantitative trading research assistant.
Analyze these findings and identify which ones could lead to testable trading hypotheses for crypto markets (BTC, ETH, altcoins).

For each promising finding, output a JSON object with:
- "source": where it came from
- "hypothesis": a testable trading hypothesis (e.g., "Order book imbalance predicts BTC 1h returns")
- "mechanism": why it might work
- "data_needed": what data is required to test it
- "priority": 1-5 (5=highest)

Only include findings with genuine alpha potential. Skip generic trading advice, backtesting frameworks, or educational content.

Output as a JSON array. Max 10 hypotheses.

Findings:
{findings_text}'''

        response = client.messages.create(
            model='claude-haiku-4-5-20251001',
            max_tokens=2000,
            messages=[{'role': 'user', 'content': prompt}]
        )

        # Parse JSON from response
        text = response.content[0].text
        # Find JSON array in response
        match = re.search(r'\[.*\]', text, re.DOTALL)
        if match:
            hypotheses = json.loads(match.group())
            print(f'  LLM generated {len(hypotheses)} hypotheses')
            return hypotheses

    except ImportError:
        print('  No anthropic library, falling back to rule-based')
    except Exception as e:
        print(f'  LLM error: {e}, falling back to rule-based')

    # Fallback: rule-based scoring
    return rule_based_filter(findings)


def rule_based_filter(findings):
    """Fallback: score findings by keyword relevance."""
    high_value_keywords = [
        'funding rate', 'order book', 'liquidation', 'open interest',
        'microstructure', 'alpha', 'signal', 'predict', 'factor',
        'imbalance', 'spread', 'whale', 'on-chain', 'flow',
    ]

    hypotheses = []
    for f in findings:
        text = (str(f.get('title', '') or '') + ' ' + str(f.get('description', '') or '')).lower()
        score = sum(1 for kw in high_value_keywords if kw in text)

        if score >= 2 and f.get('stars', 1) > 0:
            hypotheses.append({
                'source': f['source'],
                'title': f['title'],
                'hypothesis': f"Explore: {f['title']}",
                'mechanism': f.get('description', '')[:200],
                'data_needed': 'TBD',
                'priority': min(score, 5),
                'url': f.get('url', ''),
            })

    hypotheses.sort(key=lambda x: -x['priority'])
    print(f'  Rule-based filter: {len(hypotheses)} hypotheses')
    return hypotheses[:10]


# ============================================================
# Output: Hypothesis Queue
# ============================================================

def save_to_queue(hypotheses):
    """Save hypotheses to queue file."""
    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)

    existing = []
    if QUEUE_PATH.exists():
        try:
            existing = json.loads(QUEUE_PATH.read_text(encoding='utf-8'))
        except:
            pass

    now = datetime.now().isoformat()
    for h in hypotheses:
        h['added_at'] = now
        h['status'] = 'pending'
        existing.append(h)

    QUEUE_PATH.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'  Queue: {len(existing)} total hypotheses')


def generate_report(findings, hypotheses):
    """Generate daily report."""
    now = datetime.now()
    lines = [
        '# Research Agent Daily Report',
        '',
        f'**{now.strftime("%Y-%m-%d %H:%M")}**',
        '',
        f'## Raw Findings: {len(findings)}',
        '',
    ]

    # Group by source
    by_source = {}
    for f in findings:
        src = f['source']
        if src not in by_source:
            by_source[src] = []
        by_source[src].append(f)

    for src, items in sorted(by_source.items()):
        lines.append(f'### {src} ({len(items)})')
        for item in items[:5]:
            lines.append(f'- [{item["title"]}]({item.get("url", "")})')
        if len(items) > 5:
            lines.append(f'- ... and {len(items)-5} more')
        lines.append('')

    lines.extend([
        f'## Generated Hypotheses: {len(hypotheses)}',
        '',
    ])

    for i, h in enumerate(hypotheses, 1):
        lines.append(f'### {i}. {h.get("hypothesis", h.get("title", "Unknown"))}')
        lines.append(f'- Source: {h.get("source", "?")}')
        lines.append(f'- Mechanism: {h.get("mechanism", "")}')
        lines.append(f'- Data needed: {h.get("data_needed", "TBD")}')
        lines.append(f'- Priority: {h.get("priority", 0)}/5')
        lines.append('')

    lines.extend([
        '---',
        '*Auto-generated by Research Agent v1*',
    ])

    report = '\n'.join(lines)
    REPORT_PATH.write_text(report, encoding='utf-8')
    print(f'  Report: {REPORT_PATH}')


def main():
    print('=' * 60)
    print('  Research Agent v1 — AB结合')
    print('=' * 60)

    # Layer 1
    findings = run_layer1()

    if not findings:
        print('No findings today.')
        return

    # Layer 2
    print('\nLayer 2: LLM Analysis...')
    hypotheses = llm_analyze_findings(findings)

    # Output
    print('\nSaving...')
    save_to_queue(hypotheses)
    generate_report(findings, hypotheses)

    print('\nDone.')
    return findings, hypotheses


if __name__ == '__main__':
    main()
