"""
Guarded natural-language to SQL service for ServerSense AI.

SECURITY MODEL (defends against SQL injection / OWASP A03):
  * The LLM is NEVER allowed to emit raw SQL. It emits a small JSON *spec*.
  * Every field of that spec is validated against hard-coded whitelists
    (tables, columns, aggregate functions, operators).
  * The final SQL is assembled by THIS module using only whitelisted tokens,
    and all user/literal values are passed as bound parameters (%s).
  * Only SELECT queries are ever constructed; a LIMIT is always enforced.

If the spec fails validation, the query is rejected — no fallback to raw SQL.
"""
import json
import re

import psycopg2
from psycopg2.extras import RealDictCursor

import config
import llm_client

try:
    import ollama
    _OLLAMA_OK = True
except Exception:  # pragma: no cover
    _OLLAMA_OK = False

LLM_MODEL = "gemma3:1b-it-q4_K_M"

# ---- Whitelists -------------------------------------------------------------
# table -> { 'columns': {alias: sql_expr}, 'time_col': name }
_SCHEMA = {
    'cpu_analytics': {
        'table': 'nmon_cpu_analytics',
        'columns': {
            'cpu': '(avg_user_pct + avg_sys_pct + avg_wait_pct)',
            'cpu_user': 'avg_user_pct',
            'cpu_sys': 'avg_sys_pct',
            'cpu_wait': 'avg_wait_pct',
            'cpu_idle': 'avg_idle_pct',
            'cpu_saturation_events': 'cpu_saturation_events',
        },
    },
    'memory_analytics': {
        'table': 'nmon_memory_analytics',
        'columns': {
            'memory': 'avg_mem_used_pct',
            'memory_max': 'max_mem_used_pct',
            'memory_free_mb': 'avg_mem_free_mb',
            'swap': 'avg_swap_used_pct',
            'memory_pressure_events': 'memory_pressure_events',
        },
    },
    'disk_analytics': {
        'table': 'nmon_disk_analytics',
        'columns': {
            'disk_busy': 'avg_busy_pct',
            'disk_busy_max': 'max_busy_pct',
            'disk_read_mb': 'total_read_mb',
            'disk_write_mb': 'total_write_mb',
        },
    },
    'network_analytics': {
        'table': 'nmon_network_analytics',
        'columns': {
            'net_rx_kbs': 'avg_rx_kbs',
            'net_tx_kbs': 'avg_tx_kbs',
            'net_rx_mb': 'total_rx_mb',
            'net_tx_mb': 'total_tx_mb',
        },
    },
    'daily_summary': {
        'table': 'nmon_daily_summary',
        'columns': {
            'avg_cpu': 'avg_cpu_utilization',
            'peak_cpu': 'peak_cpu_utilization',
            'avg_memory': 'avg_memory_used_pct',
            'cpu_saturation_count': 'cpu_saturation_count',
            'memory_pressure_count': 'memory_pressure_count',
        },
    },
}

_AGGREGATES = {'avg': 'AVG', 'max': 'MAX', 'min': 'MIN', 'sum': 'SUM', 'count': 'COUNT'}
_ORDER_DIRS = {'asc': 'ASC', 'desc': 'DESC'}
_MAX_LIMIT = 50
_HOSTNAME_RX = re.compile(r'^[a-zA-Z0-9_\-]{1,64}$')

# Common synonyms the LLM may emit, resolved per-table to a canonical column.
# This is a convenience layer ONLY — the resolved name must still exist in the
# table's whitelist, so it cannot broaden access.
_COLUMN_ALIASES = {
    'cpu_analytics': {'avg_cpu': 'cpu', 'cpu_usage': 'cpu', 'cpu_pct': 'cpu',
                      'cpu_utilization': 'cpu', 'usage': 'cpu'},
    'memory_analytics': {'avg_memory': 'memory', 'mem': 'memory', 'ram': 'memory',
                         'peak_memory': 'memory_max', 'memory_used': 'memory'},
    'disk_analytics': {'disk': 'disk_busy', 'disk_usage': 'disk_busy',
                       'disk_util': 'disk_busy'},
    'network_analytics': {'net_rx': 'net_rx_kbs', 'net_tx': 'net_tx_kbs',
                          'rx': 'net_rx_kbs', 'tx': 'net_tx_kbs'},
    'daily_summary': {'cpu': 'avg_cpu', 'memory': 'avg_memory', 'mem': 'avg_memory'},
}


class NLQueryError(Exception):
    pass


def _connect():
    return psycopg2.connect(
        dbname="nmon_db", user="MnsUser", password="NMON2026",
        host="localhost", port="5432"
    )


def _build_spec_prompt(question, hostnames):
    schema_desc = []
    for key, meta in _SCHEMA.items():
        cols = ", ".join(meta['columns'].keys())
        schema_desc.append(f"- {key}: {cols}")
    schema_text = "\n".join(schema_desc)
    host_text = ", ".join(hostnames) if hostnames else "(none known)"
    return f"""You translate a monitoring question into a STRICT JSON query spec.
You must ONLY use the datasets, columns, and options listed. Never invent names.

Datasets and their selectable columns:
{schema_text}

Known server hostnames: {host_text}

Return ONLY a JSON object (no prose) with this shape:
{{
  "table": "<one dataset key>",
  "metric": "<one column from that dataset>",
  "aggregate": "avg|max|min|sum|count",
  "group_by_host": true|false,
  "hostname": "<one known hostname or null>",
  "order": "asc|desc",
  "limit": <integer 1-50>
}}

Question: {question}

JSON:"""


def _extract_json(text):
    text = text.strip()
    # strip code fences
    text = re.sub(r'^```(json)?', '', text).strip()
    text = re.sub(r'```$', '', text).strip()
    start, end = text.find('{'), text.rfind('}')
    if start == -1 or end == -1:
        raise NLQueryError("LLM did not return a JSON spec.")
    return json.loads(text[start:end + 1])


def _deterministic_spec(question, hostnames):
    """Build a whitelist-compatible spec for common explicit aggregates."""
    text = (question or '').lower()
    aggregate_patterns = (
        ('count', r'\b(?:count|how many|number of)\b'),
        ('avg', r'\b(?:average|avg|mean)\b'),
        ('max', r'\b(?:maximum|max|peak|highest)\b'),
        ('min', r'\b(?:minimum|min|lowest)\b'),
        ('sum', r'\b(?:sum|total of)\b'),
    )
    aggregate = next(
        (name for name, pattern in aggregate_patterns if re.search(pattern, text)),
        None,
    )
    if aggregate is None:
        return None

    metric_patterns = (
        ('memory_analytics', 'memory_pressure_events', r'\bmemory\s+pressure\s+events?\b'),
        ('cpu_analytics', 'cpu_saturation_events', r'\bcpu\s+saturation\s+events?\b'),
        ('cpu_analytics', 'cpu_wait', r'\bcpu\s+(?:i/?o\s+)?wait\b'),
        ('disk_analytics', 'disk_read_mb', r'\bdisk\s+read\b'),
        ('disk_analytics', 'disk_write_mb', r'\bdisk\s+write\b'),
        ('network_analytics', 'net_rx_kbs', r'\b(?:network\s+)?rx\b'),
        ('network_analytics', 'net_tx_kbs', r'\b(?:network\s+)?tx\b'),
        ('cpu_analytics', 'cpu', r'\b(?:cpu|processor)\b'),
        ('memory_analytics', 'memory', r'\b(?:memory|mem|ram)\b'),
        ('disk_analytics', 'disk_busy', r'\b(?:disk|storage)\b'),
    )
    metric_match = next(
        (
            (table, metric)
            for table, metric, pattern in metric_patterns
            if re.search(pattern, text)
        ),
        None,
    )
    if metric_match is None:
        return None

    hostname = next(
        (host for host in hostnames if host.lower() in text),
        None,
    )
    table, metric = metric_match
    return {
        'table': table,
        'metric': metric,
        'aggregate': aggregate,
        'group_by_host': hostname is None,
        'hostname': hostname,
        'order': 'desc',
        'limit': 10,
    }


def _validate_spec(spec, hostnames):
    """Validate every field against whitelists. Returns a clean spec dict."""
    if not isinstance(spec, dict):
        raise NLQueryError("Spec is not an object.")

    table_key = str(spec.get('table', '')).strip()
    if table_key not in _SCHEMA:
        raise NLQueryError(f"Unknown dataset '{table_key}'.")
    meta = _SCHEMA[table_key]

    metric = str(spec.get('metric', '')).strip()
    if metric not in meta['columns']:
        # Try a per-table synonym before rejecting
        alias = _COLUMN_ALIASES.get(table_key, {}).get(metric.lower())
        if alias and alias in meta['columns']:
            metric = alias
        else:
            raise NLQueryError(f"Unknown column '{metric}' for dataset '{table_key}'.")

    aggregate = str(spec.get('aggregate', 'avg')).strip().lower()
    if aggregate not in _AGGREGATES:
        aggregate = 'avg'

    order = str(spec.get('order', 'desc')).strip().lower()
    if order not in _ORDER_DIRS:
        order = 'desc'

    group_by_host = bool(spec.get('group_by_host', True))

    hostname = spec.get('hostname')
    if hostname in (None, '', 'null', 'None'):
        hostname = None
    else:
        hostname = str(hostname).strip()
        if not _HOSTNAME_RX.match(hostname):
            raise NLQueryError("Invalid hostname format.")
        # must be a known host to avoid scanning arbitrary values
        if hostnames and hostname not in hostnames:
            raise NLQueryError(f"Unknown hostname '{hostname}'.")

    try:
        limit = int(spec.get('limit', 10))
    except (TypeError, ValueError):
        limit = 10
    limit = max(1, min(_MAX_LIMIT, limit))

    return {
        'table_key': table_key,
        'metric': metric,
        'aggregate': aggregate,
        'group_by_host': group_by_host,
        'hostname': hostname,
        'order': order,
        'limit': limit,
    }


def _assemble_sql(clean):
    """Build a parameterized SELECT from validated tokens only."""
    meta = _SCHEMA[clean['table_key']]
    table = meta['table']
    expr = meta['columns'][clean['metric']]
    agg = _AGGREGATES[clean['aggregate']]
    order_dir = _ORDER_DIRS[clean['order']]
    value_alias = f"{clean['aggregate']}_{clean['metric']}"

    params = []
    where = ""
    if clean['hostname']:
        where = "WHERE hostname = %s"
        params.append(clean['hostname'])

    if clean['group_by_host']:
        sql = (f"SELECT hostname, {agg}({expr})::numeric(12,2) AS {value_alias} "
               f"FROM {table} {where} GROUP BY hostname "
               f"ORDER BY {value_alias} {order_dir} LIMIT %s")
    else:
        sql = (f"SELECT {agg}({expr})::numeric(12,2) AS {value_alias} "
               f"FROM {table} {where} LIMIT %s")
    params.append(clean['limit'])
    return sql, params, value_alias


def answer_nl_query(question, hostnames=None):
    """
    Full pipeline: question -> validated spec -> safe SQL -> rows.

    Returns dict {sql, rows, value_alias, spec} or raises NLQueryError.
    """
    if config.LLM_PROVIDER == 'local' and not _OLLAMA_OK:
        raise NLQueryError("LLM backend unavailable.")
    hostnames = hostnames or []

    spec = _deterministic_spec(question, hostnames)
    if spec is None:
        resp = llm_client.chat(
            model=LLM_MODEL,
            messages=[{'role': 'user', 'content': _build_spec_prompt(question, hostnames)}],
            options={'temperature': 0.0},
        )
        raw = resp['message']['content']
        spec = _extract_json(raw)
    clean = _validate_spec(spec, hostnames)
    sql, params, value_alias = _assemble_sql(clean)

    conn = _connect()
    try:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
    finally:
        conn.close()

    return {'sql': sql, 'rows': [dict(r) for r in rows],
            'value_alias': value_alias, 'spec': clean}


def format_nl_result(result):
    """Render NL query rows as chatbot markdown."""
    rows = result['rows']
    alias = result['value_alias']
    spec = result['spec']
    if not rows:
        return "No matching data found for that query."
    pretty_metric = spec['metric'].replace('_', ' ')
    lines = [f"**Query result** ({spec['aggregate']} {pretty_metric}):\n"]
    for r in rows:
        if 'hostname' in r:
            lines.append(f"  - {r['hostname']}: {r.get(alias)}")
        else:
            lines.append(f"  - {r.get(alias)}")
    return "\n".join(lines)
