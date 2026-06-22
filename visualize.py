import os
import sys
from dotenv import load_dotenv
import json
from neo4j import GraphDatabase
from pyvis.network import Network

# Load environment variables
load_dotenv(override=True)

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

if not all([NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD]):
    print("Error: Missing database credentials in environment or .env file.")
    print("Please ensure NEO4J_URI, NEO4J_USER, and NEO4J_PASSWORD are set.")
    sys.exit(1)

# Limit the number of connections fetched from Neo4j to prevent browser lag/crashes
MAX_CONNECTIONS = 500

# Style configuration for different node labels
COLOR_MAP = {
    "Document": "#2ecc71",   # Emerald Green
    "Chunk": "#3498db",      # Soft Blue
    "__Chunk__": "#3498db",  # Soft Blue
    "Entity": "#e67e22",     # Orange
    "__Entity__": "#e67e22"  # Orange
}

DEFAULT_COLOR = "#95a5a6"    # Cool Grey

def get_node_style(labels, label_text, title_text):
    """
    Determines color, size, and tooltip (title) for a node based on its labels.
    """
    color = DEFAULT_COLOR
    size = 15
    
    # Check if any label has a defined style
    for label in labels:
        if label in COLOR_MAP:
            color = COLOR_MAP[label]
            if "Document" in label:
                size = 25
            elif "Chunk" in label or "__Chunk__" in label:
                size = 20
            elif "Entity" in label or "__Entity__" in label:
                size = 18
            break
            
    # Formulate a nice tooltip (HTML hover title)
    tooltip = f"<b>Labels:</b> {', '.join(labels)}<br><b>Name:</b> {label_text}"
    if title_text:
        # Truncate long descriptions or texts for cleaner hovers
        truncated_text = title_text[:150] + "..." if len(title_text) > 150 else title_text
        tooltip += f"<br><b>Content:</b> {truncated_text}"
        
    return color, size, tooltip

def main():
    print("Connecting to Neo4j database...")
    try:
        driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        # Test connection
        driver.verify_connectivity()
    except Exception as e:
        print(f"Failed to connect to Neo4j: {e}")
        sys.exit(1)

    print(f"Fetching graph connections (limit {MAX_CONNECTIONS})...")
    
    # Query retrieving source nodes, relationships, and target nodes with metadata
    cypher_query = f"""
    MATCH (n)-[r]->(m)
    RETURN 
        elementId(n) AS source_id, 
        labels(n) AS source_labels, 
        coalesce(n.name, n.title, n.id, elementId(n)) AS source_label_val,
        coalesce(n.description, n.text, "") AS source_title_val,
        type(r) AS rel_type,
        elementId(m) AS target_id, 
        labels(m) AS target_labels, 
        coalesce(m.name, m.title, m.id, elementId(m)) AS target_label_val,
        coalesce(m.description, m.text, "") AS target_title_val
    LIMIT {MAX_CONNECTIONS}
    """

    
    records = []
    try:
        with driver.session() as session:
            result = session.run(cypher_query)
            records = [dict(record) for record in result]
    except Exception as e:
        print(f"Error executing Cypher query: {e}")
        driver.close()
        sys.exit(1)
        
    driver.close()
    
    if not records:
        print("\nNo connections found in the database. Add some documents first!")
        return

    print(f"Found {len(records)} connections. Compiling graph data...")

    added_nodes = set()
    nodes = []
    edges = []

    for record in records:
        src_id = record["source_id"]
        tgt_id = record["target_id"]
        
        # 1. Add Source Node if not already added
        if src_id not in added_nodes:
            color, size, tooltip = get_node_style(
                record["source_labels"], 
                record["source_label_val"], 
                record["source_title_val"]
            )
            nodes.append({
                "id": src_id,
                "label": record["source_label_val"],
                "color": color,
                "size": size,
                "labels": list(record["source_labels"]),
                "content": record["source_title_val"]
            })
            added_nodes.add(src_id)
            
        # 2. Add Target Node if not already added
        if tgt_id not in added_nodes:
            color, size, tooltip = get_node_style(
                record["target_labels"], 
                record["target_label_val"], 
                record["target_title_val"]
            )
            nodes.append({
                "id": tgt_id,
                "label": record["target_label_val"],
                "color": color,
                "size": size,
                "labels": list(record["target_labels"]),
                "content": record["target_title_val"]
            })
            added_nodes.add(tgt_id)
            
        # 3. Add Relationship Edge
        edges.append({
            "from": src_id,
            "to": tgt_id,
            "label": record["rel_type"]
        })

    # Serialize data to JSON
    nodes_json = json.dumps(nodes, ensure_ascii=False)
    edges_json = json.dumps(edges, ensure_ascii=False)

    # Custom HTML Template with modern dashboard design
    html_content = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Knowledge Graph Connections Dashboard</title>
    <!-- Fonts -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Outfit:wght@400;500;600;700&display=swap" rel="stylesheet">
    <!-- vis-network CSS -->
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/vis-network/9.1.2/dist/dist/vis-network.min.css" />
    <script src="https://cdnjs.cloudflare.com/ajax/libs/vis-network/9.1.2/dist/vis-network.min.js"></script>
    <style>
        :root {
            --bg-main: #090d16;
            --bg-sidebar: #0f1626;
            --bg-panel: rgba(30, 41, 59, 0.45);
            --border-color: rgba(255, 255, 255, 0.08);
            --text-primary: #f3f4f6;
            --text-secondary: #9ca3af;
            --accent: #3b82f6;
            --accent-hover: #1d4ed8;
            
            --color-doc: #10b981;    /* Emerald */
            --color-chunk: #3b82f6;  /* Blue */
            --color-entity: #f59e0b; /* Amber */
            --color-other: #6b7280;  /* Grey */
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }

        body {
            font-family: 'Inter', sans-serif;
            background-color: var(--bg-main);
            color: var(--text-primary);
            height: 100vh;
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }

        header {
            height: 70px;
            background-color: var(--bg-sidebar);
            border-bottom: 1px solid var(--border-color);
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0 24px;
            z-index: 10;
        }

        .logo-container {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .logo-title-group {
            display: flex;
            flex-direction: column;
        }

        .logo-title {
            font-family: 'Outfit', sans-serif;
            font-size: 20px;
            font-weight: 600;
            letter-spacing: -0.5px;
            color: #ffffff;
        }

        .logo-subtitle {
            color: var(--text-secondary);
            font-size: 11px;
        }

        .stats-bar {
            display: flex;
            gap: 16px;
            align-items: center;
        }

        .stat-pill {
            background: rgba(255, 255, 255, 0.04);
            border: 1px solid var(--border-color);
            border-radius: 30px;
            padding: 6px 12px;
            font-size: 12px;
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .stat-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
        }

        .dot-doc { background-color: var(--color-doc); }
        .dot-chunk { background-color: var(--color-chunk); }
        .dot-entity { background-color: var(--color-entity); }
        .dot-total { background-color: #f3f4f6; }
        .dot-edges { background-color: #9ca3af; }

        .stat-value {
            font-weight: 600;
            color: #ffffff;
        }

        .main-content {
            flex: 1;
            display: flex;
            height: calc(100vh - 70px);
            position: relative;
        }

        .canvas-container {
            flex: 1;
            height: 100%;
            position: relative;
        }

        #mynetwork {
            width: 100%;
            height: 100%;
            background-color: var(--bg-main);
        }

        .sidebar {
            width: 380px;
            height: 100%;
            background-color: var(--bg-sidebar);
            border-left: 1px solid var(--border-color);
            display: flex;
            flex-direction: column;
            z-index: 5;
            overflow: hidden;
        }

        .sidebar-section {
            padding: 20px;
            border-bottom: 1px solid var(--border-color);
        }

        .sidebar-section.scrollable {
            border-bottom: none;
            flex: 1;
            overflow-y: auto;
        }

        .sidebar-section.scrollable::-webkit-scrollbar {
            width: 6px;
        }

        .sidebar-section.scrollable::-webkit-scrollbar-thumb {
            background: rgba(255, 255, 255, 0.1);
            border-radius: 3px;
        }

        .section-title {
            font-family: 'Outfit', sans-serif;
            font-size: 13px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.8px;
            color: var(--text-secondary);
            margin-bottom: 14px;
        }

        .search-container {
            position: relative;
            width: 100%;
        }

        .search-input {
            width: 100%;
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba(255, 255, 255, 0.1);
            border-radius: 8px;
            padding: 10px 14px 10px 38px;
            color: var(--text-primary);
            font-size: 14px;
            transition: all 0.2s ease;
        }

        .search-input:focus {
            outline: none;
            border-color: var(--accent);
            background: rgba(255, 255, 255, 0.08);
            box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.25);
        }

        .search-icon {
            position: absolute;
            left: 12px;
            top: 50%;
            transform: translateY(-50%);
            color: var(--text-secondary);
            pointer-events: none;
            display: flex;
            align-items: center;
        }

        .filter-group {
            display: flex;
            flex-direction: column;
            gap: 10px;
        }

        .filter-item {
            display: flex;
            align-items: center;
            justify-content: space-between;
            cursor: pointer;
        }

        .filter-checkbox-label {
            display: flex;
            align-items: center;
            gap: 10px;
            font-size: 13.5px;
        }

        .filter-checkbox {
            appearance: none;
            width: 18px;
            height: 18px;
            border-radius: 4px;
            border: 1.5px solid rgba(255, 255, 255, 0.2);
            outline: none;
            background-color: transparent;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            transition: all 0.15s ease;
        }

        .filter-checkbox:checked {
            background-color: var(--accent);
            border-color: var(--accent);
        }

        .filter-checkbox:checked::after {
            content: "";
            display: block;
            width: 4px;
            height: 8px;
            border: solid white;
            border-width: 0 2px 2px 0;
            transform: rotate(45deg) translate(-0.5px, -1px);
        }

        .filter-count {
            font-size: 11px;
            color: var(--text-secondary);
            background: rgba(255, 255, 255, 0.05);
            padding: 2px 6px;
            border-radius: 10px;
            font-weight: 500;
        }

        .action-buttons {
            display: flex;
            gap: 10px;
            margin-top: 10px;
        }

        .btn-action {
            flex: 1;
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba(255, 255, 255, 0.1);
            border-radius: 6px;
            padding: 8px 10px;
            font-size: 12px;
            font-weight: 500;
            color: var(--text-primary);
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            cursor: pointer;
            transition: all 0.2s ease;
        }

        .btn-action:hover {
            background: rgba(255, 255, 255, 0.1);
            border-color: rgba(255, 255, 255, 0.2);
        }

        .btn-inactive {
            background: rgba(239, 68, 68, 0.1);
            border-color: rgba(239, 68, 68, 0.2);
            color: #ef4444;
        }

        .btn-inactive:hover {
            background: rgba(239, 68, 68, 0.18);
            border-color: rgba(239, 68, 68, 0.3);
        }

        /* Inspector panel styling */
        .inspector-placeholder {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            height: 100%;
            color: var(--text-secondary);
            text-align: center;
            padding: 40px 20px;
        }

        .inspector-placeholder svg {
            margin-bottom: 16px;
            color: rgba(255, 255, 255, 0.08);
        }

        .inspector-panel {
            display: none;
        }

        .inspector-header {
            margin-bottom: 16px;
        }

        .inspector-title {
            font-family: 'Outfit', sans-serif;
            font-size: 18px;
            font-weight: 600;
            line-height: 1.3;
            margin-bottom: 8px;
            word-break: break-word;
            color: #ffffff;
        }

        .badge-container {
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            margin-bottom: 8px;
        }

        .badge {
            font-size: 11px;
            font-weight: 500;
            padding: 2px 8px;
            border-radius: 12px;
            display: inline-block;
        }

        .badge-doc { background-color: rgba(16, 185, 129, 0.15); color: #10b981; border: 1px solid rgba(16, 185, 129, 0.3); }
        .badge-chunk { background-color: rgba(59, 130, 246, 0.15); color: #3b82f6; border: 1px solid rgba(59, 130, 246, 0.3); }
        .badge-entity { background-color: rgba(245, 158, 11, 0.15); color: #f59e0b; border: 1px solid rgba(245, 158, 11, 0.3); }
        .badge-other { background-color: rgba(107, 114, 128, 0.15); color: #9ca3af; border: 1px solid rgba(107, 114, 128, 0.3); }

        .badge-doc-sm { font-size: 9px; padding: 1px 6px; background-color: rgba(16, 185, 129, 0.1); color: #10b981; border: 1px solid rgba(16, 185, 129, 0.2); }
        .badge-chunk-sm { font-size: 9px; padding: 1px 6px; background-color: rgba(59, 130, 246, 0.1); color: #3b82f6; border: 1px solid rgba(59, 130, 246, 0.2); }
        .badge-entity-sm { font-size: 9px; padding: 1px 6px; background-color: rgba(245, 158, 11, 0.1); color: #f59e0b; border: 1px solid rgba(245, 158, 11, 0.2); }

        .node-meta {
            font-size: 11px;
            color: var(--text-secondary);
            margin-bottom: 12px;
        }

        .inspector-body {
            display: flex;
            flex-direction: column;
            gap: 16px;
        }

        .inspector-label {
            font-size: 11px;
            font-weight: 600;
            color: var(--text-secondary);
            text-transform: uppercase;
            letter-spacing: 0.5px;
            margin-bottom: 6px;
        }

        .inspector-description {
            font-size: 13px;
            line-height: 1.5;
            color: #d1d5db;
            background: rgba(0, 0, 0, 0.2);
            border: 1px solid rgba(255, 255, 255, 0.05);
            border-radius: 6px;
            padding: 10px;
            max-height: 220px;
            overflow-y: auto;
            white-space: pre-wrap;
            word-break: break-word;
        }

        .inspector-description::-webkit-scrollbar {
            width: 4px;
        }
        .inspector-description::-webkit-scrollbar-thumb {
            background: rgba(255, 255, 255, 0.1);
            border-radius: 2px;
        }

        .connections-list {
            display: flex;
            flex-direction: column;
            gap: 8px;
            max-height: 220px;
            overflow-y: auto;
            padding-right: 2px;
        }

        .connections-list::-webkit-scrollbar {
            width: 4px;
        }
        .connections-list::-webkit-scrollbar-thumb {
            background: rgba(255, 255, 255, 0.1);
            border-radius: 2px;
        }

        .connection-item {
            background: rgba(255, 255, 255, 0.02);
            border: 1px solid rgba(255, 255, 255, 0.05);
            border-radius: 6px;
            padding: 8px 10px;
            cursor: pointer;
            transition: all 0.2s ease;
            display: flex;
            flex-direction: column;
            gap: 4px;
        }

        .connection-item:hover {
            background: rgba(59, 130, 246, 0.08);
            border-color: rgba(59, 130, 246, 0.25);
        }

        .connection-rel {
            font-size: 9px;
            font-weight: 700;
            color: var(--accent);
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }

        .connection-target {
            display: flex;
            align-items: center;
            gap: 6px;
            overflow: hidden;
        }

        .connection-name {
            font-size: 12px;
            font-weight: 500;
            color: var(--text-primary);
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }

        /* Float controls */
        .canvas-controls {
            position: absolute;
            bottom: 24px;
            left: 24px;
            display: flex;
            gap: 8px;
            z-index: 4;
        }

        .canvas-controls button {
            background: rgba(15, 22, 38, 0.85);
            backdrop-filter: blur(8px);
            border: 1px solid rgba(255, 255, 255, 0.1);
            color: var(--text-primary);
            width: 38px;
            height: 38px;
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            transition: all 0.15s ease;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.4);
        }

        .canvas-controls button:hover {
            background: var(--accent);
            border-color: var(--accent);
            color: #ffffff;
        }

        /* vis-network custom adjustments */
        div.vis-tooltip {
            background-color: #0f172a !important;
            border: 1px solid rgba(255, 255, 255, 0.15) !important;
            color: #f3f4f6 !important;
            font-family: 'Inter', sans-serif !important;
            font-size: 12px !important;
            padding: 8px 12px !important;
            border-radius: 6px !important;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.5) !important;
            max-width: 300px;
        }
    </style>
</head>
<body>
    <header>
        <div class="logo-container">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="12" cy="12" r="10"/>
                <path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/>
                <path d="M2 12h20"/>
            </svg>
            <div class="logo-title-group">
                <span class="logo-title">GraphRAG Connections</span>
                <span class="logo-subtitle">Interactive Knowledge Graph Dashboard</span>
            </div>
        </div>
        <div class="stats-bar">
            <div class="stat-pill" title="Total Nodes">
                <div class="stat-dot dot-total"></div>
                <span>Nodes: <span class="stat-value" id="stat-total-nodes">0</span></span>
            </div>
            <div class="stat-pill" title="Total Edges/Relationships">
                <div class="stat-dot dot-edges"></div>
                <span>Relationships: <span class="stat-value" id="stat-edges">0</span></span>
            </div>
            <div class="stat-pill" title="Document Nodes">
                <div class="stat-dot dot-doc"></div>
                <span>Documents: <span class="stat-value" id="stat-docs">0</span></span>
            </div>
            <div class="stat-pill" title="Chunk Nodes">
                <div class="stat-dot dot-chunk"></div>
                <span>Chunks: <span class="stat-value" id="stat-chunks">0</span></span>
            </div>
            <div class="stat-pill" title="Entity Nodes">
                <div class="stat-dot dot-entity"></div>
                <span>Entities: <span class="stat-value" id="stat-entities">0</span></span>
            </div>
        </div>
    </header>

    <div class="main-content">
        <div class="canvas-container">
            <div id="mynetwork"></div>
            
            <div class="canvas-controls">
                <button id="btn-zoom-in" title="Zoom In">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="5" x2="12" y2="19"></line><line x1="5" y1="12" x2="19" y2="12"></line></svg>
                </button>
                <button id="btn-zoom-out" title="Zoom Out">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"></line></svg>
                </button>
                <button id="btn-zoom-fit" title="Fit to Screen">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/></svg>
                </button>
            </div>
        </div>

        <div class="sidebar">
            <div class="sidebar-section">
                <div class="section-title">Search & Filters</div>
                <div class="search-container" style="margin-bottom: 14px;">
                    <div class="search-icon">
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
                    </div>
                    <input type="text" id="search-input" class="search-input" placeholder="Search by name or content...">
                </div>
                
                <div class="filter-group">
                    <label class="filter-item">
                        <span class="filter-checkbox-label">
                            <input type="checkbox" id="filter-docs" class="filter-checkbox" checked>
                            <span class="stat-dot dot-doc" style="display:inline-block;"></span>
                            Documents
                        </span>
                        <span class="filter-count" id="count-docs">0</span>
                    </label>
                    <label class="filter-item">
                        <span class="filter-checkbox-label">
                            <input type="checkbox" id="filter-chunks" class="filter-checkbox" checked>
                            <span class="stat-dot dot-chunk" style="display:inline-block;"></span>
                            Chunks
                        </span>
                        <span class="filter-count" id="count-chunks">0</span>
                    </label>
                    <label class="filter-item">
                        <span class="filter-checkbox-label">
                            <input type="checkbox" id="filter-entities" class="filter-checkbox" checked>
                            <span class="stat-dot dot-entity" style="display:inline-block;"></span>
                            Entities
                        </span>
                        <span class="filter-count" id="count-entities">0</span>
                    </label>
                </div>

                <div class="action-buttons">
                    <button class="btn-action" id="btn-toggle-physics">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>
                        Pause Layout
                    </button>
                    <button class="btn-action" id="btn-reset-view">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"></path><polyline points="3 3 3 8 8 8"></polyline></svg>
                        Reset Graph
                    </button>
                </div>
            </div>

            <div class="sidebar-section scrollable">
                <div class="section-title">Element Details</div>
                
                <div id="inspector-placeholder" class="inspector-placeholder">
                    <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                        <circle cx="18" cy="5" r="3"/>
                        <circle cx="6" cy="12" r="3"/>
                        <circle cx="18" cy="19" r="3"/>
                        <line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/>
                        <line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/>
                    </svg>
                    <p style="font-size: 13px;">Click on any node in the graph to inspect its full properties and relationships.</p>
                </div>

                <div id="inspector-panel" class="inspector-panel">
                    <div class="inspector-header">
                        <div id="inspector-type-container" class="badge-container"></div>
                        <h3 id="inspector-title" class="inspector-title">Node Title</h3>
                        <div class="node-meta">ID: <span id="inspector-id">N/A</span></div>
                    </div>
                    
                    <div class="inspector-body">
                        <div>
                            <div class="inspector-label">Content / Description</div>
                            <div id="inspector-description" class="inspector-description">Description text...</div>
                        </div>
                        <div>
                            <div class="inspector-label">Connected Elements</div>
                            <div id="inspector-connections" class="connections-list"></div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <script>
        const originalNodes = NODE_DATA_PLACEHOLDER;
        const originalEdges = EDGE_DATA_PLACEHOLDER;

        let nodesDataset = new vis.DataSet([]);
        let edgesDataset = new vis.DataSet([]);
        let network = null;
        let allNodes = [];
        let allEdges = [];
        let selectedNodeId = null;
        let physicsEnabled = true;
        let searchQuery = "";
        
        let activeFilters = {
            Document: true,
            Chunk: true,
            Entity: true
        };

        function getNodeType(labels) {
            if (!labels) return 'Entity';
            const labelSet = new Set(labels);
            if (labelSet.has('Document')) return 'Document';
            if (labelSet.has('Chunk') || labelSet.has('__Chunk__')) return 'Chunk';
            return 'Entity';
        }

        function initData() {
            allNodes = JSON.parse(JSON.stringify(originalNodes));
            allEdges = JSON.parse(JSON.stringify(originalEdges));
            
            // Format nodes
            allNodes.forEach(node => {
                node.originalColor = node.color;
                
                // Add clean fonts and styling
                node.font = {
                    color: '#ffffff',
                    size: 13,
                    face: 'Inter, sans-serif',
                    strokeWidth: 2,
                    strokeColor: '#0b0f19'
                };
                node.borderWidth = 1.5;
                node.shadow = {
                    enabled: true,
                    color: 'rgba(0,0,0,0.4)',
                    size: 6,
                    x: 2,
                    y: 2
                };
            });
            
            // Format edges
            allEdges.forEach(edge => {
                edge.arrows = {
                    to: { enabled: true, scaleFactor: 0.5 }
                };
                edge.color = {
                    color: 'rgba(255, 255, 255, 0.12)',
                    highlight: '#3b82f6',
                    hover: '#3b82f6',
                    inherit: false
                };
                edge.smooth = {
                    type: 'continuous',
                    roundness: 0.5
                };
                edge.font = {
                    size: 9,
                    face: 'Inter, sans-serif',
                    color: '#9ca3af',
                    strokeWidth: 0,
                    align: 'middle'
                };
            });
            
            nodesDataset.add(allNodes);
            edgesDataset.add(allEdges);
            
            // Calculate absolute counts for the categories in original list
            let docTotal = 0, chunkTotal = 0, entityTotal = 0;
            allNodes.forEach(n => {
                const type = getNodeType(n.labels);
                if (type === 'Document') docTotal++;
                else if (type === 'Chunk') chunkTotal++;
                else if (type === 'Entity') entityTotal++;
            });
            document.getElementById('count-docs').innerText = docTotal;
            document.getElementById('count-chunks').innerText = chunkTotal;
            document.getElementById('count-entities').innerText = entityTotal;

            updateStats();
        }

        function updateStats() {
            const visibleNodes = nodesDataset.get();
            const visibleEdges = edgesDataset.get();
            
            let docCount = 0;
            let chunkCount = 0;
            let entityCount = 0;
            
            visibleNodes.forEach(node => {
                const type = getNodeType(node.labels);
                if (type === 'Document') docCount++;
                else if (type === 'Chunk') chunkCount++;
                else if (type === 'Entity') entityCount++;
            });
            
            document.getElementById('stat-docs').innerText = docCount;
            document.getElementById('stat-chunks').innerText = chunkCount;
            document.getElementById('stat-entities').innerText = entityCount;
            document.getElementById('stat-total-nodes').innerText = visibleNodes.length;
            document.getElementById('stat-edges').innerText = visibleEdges.length;
        }

        function applyFilters() {
            const visibleNodes = [];
            const hiddenNodeIds = new Set();
            
            allNodes.forEach(node => {
                const type = getNodeType(node.labels);
                const matchesSearch = searchQuery === "" || 
                    node.label.toLowerCase().includes(searchQuery) ||
                    (node.content && node.content.toLowerCase().includes(searchQuery));
                
                const isVisible = activeFilters[type] && matchesSearch;
                
                if (isVisible) {
                    node.color = node.originalColor;
                    node.font.color = '#ffffff';
                    visibleNodes.push(node);
                } else {
                    hiddenNodeIds.add(node.id);
                }
            });
            
            nodesDataset.clear();
            nodesDataset.add(visibleNodes);
            
            const visibleEdges = allEdges.filter(edge => {
                return !hiddenNodeIds.has(edge.from) && !hiddenNodeIds.has(edge.to);
            });
            
            edgesDataset.clear();
            edgesDataset.add(visibleEdges);
            
            // If the selected node was hidden, clear details
            if (selectedNodeId && hiddenNodeIds.has(selectedNodeId)) {
                selectedNodeId = null;
                clearNodeDetails();
            }
            
            updateStats();
        }

        function highlightNeighborhood(nodeId) {
            const connectedNodes = network.getConnectedNodes(nodeId);
            
            const nodeUpdates = [];
            nodesDataset.forEach(node => {
                const isConnected = connectedNodes.includes(node.id) || node.id === nodeId;
                nodeUpdates.push({
                    id: node.id,
                    color: isConnected ? node.originalColor : 'rgba(100, 116, 139, 0.12)',
                    font: {
                        color: isConnected ? '#ffffff' : 'rgba(148, 163, 184, 0.2)'
                    }
                });
            });
            nodesDataset.update(nodeUpdates);
            
            const edgeUpdates = [];
            edgesDataset.forEach(edge => {
                const isConnected = (edge.from === nodeId || edge.to === nodeId);
                edgeUpdates.push({
                    id: edge.id,
                    color: isConnected ? '#3b82f6' : 'rgba(100, 116, 139, 0.04)',
                    width: isConnected ? 2.5 : 1.5
                });
            });
            edgesDataset.update(edgeUpdates);
        }

        function resetHighlight() {
            const nodeUpdates = [];
            nodesDataset.forEach(node => {
                nodeUpdates.push({
                    id: node.id,
                    color: node.originalColor,
                    font: { color: '#ffffff' }
                });
            });
            nodesDataset.update(nodeUpdates);
            
            const edgeUpdates = [];
            edgesDataset.forEach(edge => {
                edgeUpdates.push({
                    id: edge.id,
                    color: {
                        color: 'rgba(255, 255, 255, 0.12)',
                        highlight: '#3b82f6',
                        hover: '#3b82f6'
                    },
                    width: 1.5
                });
            });
            edgesDataset.update(edgeUpdates);
        }

        function showNodeDetails(nodeId) {
            const node = nodesDataset.get(nodeId);
            if (!node) return;
            
            const type = getNodeType(node.labels);
            
            let badgeClass = 'badge-other';
            if (type === 'Document') badgeClass = 'badge-doc';
            else if (type === 'Chunk') badgeClass = 'badge-chunk';
            else if (type === 'Entity') badgeClass = 'badge-entity';
            
            const badgesHtml = node.labels.map(l => `<span class="badge ${badgeClass}">${l}</span>`).join(' ');
            
            document.getElementById('inspector-title').innerText = node.label || 'Unnamed Node';
            document.getElementById('inspector-type-container').innerHTML = badgesHtml;
            document.getElementById('inspector-id').innerText = node.id;
            
            const textContent = node.content || "No description or text content available.";
            document.getElementById('inspector-description').innerText = textContent;
            
            // Get connected elements
            const connectedNodes = network.getConnectedNodes(nodeId);
            const connectedEdges = network.getConnectedEdges(nodeId);
            
            let connectionsHtml = "";
            if (connectedNodes.length === 0) {
                connectionsHtml = `<div style="font-size:12px; color:var(--text-secondary); text-align:center; padding:15px 0;">No direct connections.</div>`;
            } else {
                connectionsHtml = `<div class="connections-list">`;
                connectedNodes.forEach((connNodeId, idx) => {
                    const connNode = nodesDataset.get(connNodeId) || allNodes.find(n => n.id === connNodeId);
                    if (!connNode) return;
                    
                    const edgeId = connectedEdges[idx];
                    const edge = edgesDataset.get(edgeId) || allEdges.find(e => e.id === edgeId);
                    const relType = edge ? edge.label || 'LINKED_TO' : 'LINKED_TO';
                    const connType = getNodeType(connNode.labels);
                    
                    let badgeClass = 'badge-other';
                    if (connType === 'Document') badgeClass = 'badge-doc-sm';
                    else if (connType === 'Chunk') badgeClass = 'badge-chunk-sm';
                    else if (connType === 'Entity') badgeClass = 'badge-entity-sm';
                    
                    connectionsHtml += `
                        <div class="connection-item" onclick="selectNodeById('${connNode.id}')">
                            <div class="connection-rel">${relType}</div>
                            <div class="connection-target">
                                <span class="badge ${badgeClass}">${connType}</span>
                                <span class="connection-name">${connNode.label}</span>
                            </div>
                        </div>
                    `;
                });
                connectionsHtml += `</div>`;
            }
            
            document.getElementById('inspector-connections').innerHTML = connectionsHtml;
            
            document.getElementById('inspector-placeholder').style.display = 'none';
            document.getElementById('inspector-panel').style.display = 'block';
        }

        function clearNodeDetails() {
            document.getElementById('inspector-placeholder').style.display = 'flex';
            document.getElementById('inspector-panel').style.display = 'none';
        }

        function selectNodeById(nodeId) {
            network.selectNodes([nodeId]);
            selectedNodeId = nodeId;
            showNodeDetails(nodeId);
            highlightNeighborhood(nodeId);
            network.focus(nodeId, {
                scale: 0.9,
                animation: {
                    duration: 500,
                    easingFunction: 'easeInOutQuad'
                }
            });
        }

        function drawGraph() {
            const container = document.getElementById('mynetwork');
            
            const data = {
                nodes: nodesDataset,
                edges: edgesDataset
            };
            
            const options = {
                nodes: {
                    shape: 'dot',
                    scaling: {
                        min: 15,
                        max: 30
                    }
                },
                edges: {
                    selectionWidth: 1.5,
                    hoverWidth: 1.5
                },
                physics: {
                    solver: 'barnesHut',
                    barnesHut: {
                        gravitationalConstant: -12000,
                        centralGravity: 0.08,
                        springLength: 180,
                        springConstant: 0.04,
                        damping: 0.08,
                        avoidOverlap: 1
                    },
                    stabilization: {
                        enabled: true,
                        iterations: 200,
                        updateInterval: 25
                    }
                },
                interaction: {
                    hover: true,
                    tooltipDelay: 150,
                    navigationButtons: false,
                    keyboard: true
                }
            };
            
            network = new vis.Network(container, data, options);
            
            // Events
            network.on("click", function(params) {
                if (params.nodes.length > 0) {
                    selectedNodeId = params.nodes[0];
                    showNodeDetails(selectedNodeId);
                    highlightNeighborhood(selectedNodeId);
                } else {
                    selectedNodeId = null;
                    clearNodeDetails();
                    resetHighlight();
                }
            });

            network.once("stabilizationIterationsDone", function() {
                network.fit();
            });
        }

        // Setup Event Listeners
        document.getElementById('search-input').addEventListener('input', (e) => {
            searchQuery = e.target.value.toLowerCase().trim();
            applyFilters();
        });

        document.getElementById('filter-docs').addEventListener('change', (e) => {
            activeFilters.Document = e.target.checked;
            applyFilters();
        });
        document.getElementById('filter-chunks').addEventListener('change', (e) => {
            activeFilters.Chunk = e.target.checked;
            applyFilters();
        });
        document.getElementById('filter-entities').addEventListener('change', (e) => {
            activeFilters.Entity = e.target.checked;
            applyFilters();
        });

        document.getElementById('btn-toggle-physics').addEventListener('click', () => {
            physicsEnabled = !physicsEnabled;
            network.setOptions({ physics: { enabled: physicsEnabled } });
            
            const btn = document.getElementById('btn-toggle-physics');
            if (physicsEnabled) {
                btn.innerHTML = `
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>
                    Pause Layout
                `;
                btn.classList.remove('btn-inactive');
            } else {
                btn.innerHTML = `
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>
                    Resume Layout
                `;
                btn.classList.add('btn-inactive');
            }
        });

        document.getElementById('btn-reset-view').addEventListener('click', () => {
            document.getElementById('search-input').value = "";
            searchQuery = "";
            
            document.getElementById('filter-docs').checked = true;
            document.getElementById('filter-chunks').checked = true;
            document.getElementById('filter-entities').checked = true;
            
            activeFilters.Document = true;
            activeFilters.Chunk = true;
            activeFilters.Entity = true;
            
            applyFilters();
            
            selectedNodeId = null;
            clearNodeDetails();
            resetHighlight();
            
            network.fit({
                animation: {
                    duration: 500,
                    easingFunction: 'easeInOutQuad'
                }
            });
        });

        document.getElementById('btn-zoom-in').addEventListener('click', () => {
            network.moveTo({
                scale: network.getScale() * 1.3,
                animation: { duration: 150 }
            });
        });
        document.getElementById('btn-zoom-out').addEventListener('click', () => {
            network.moveTo({
                scale: network.getScale() / 1.3,
                animation: { duration: 150 }
            });
        });
        document.getElementById('btn-zoom-fit').addEventListener('click', () => {
            network.fit({ animation: { duration: 400 } });
        });

        // Start
        initData();
        drawGraph();
    </script>
</body>
</html>"""

    # Inject serialized JSON node & edge data
    html_content = html_content.replace("NODE_DATA_PLACEHOLDER", nodes_json)
    html_content = html_content.replace("EDGE_DATA_PLACEHOLDER", edges_json)

    output_filename = "graph_visualization.html"
    try:
        with open(output_filename, "w", encoding="utf-8") as f:
            f.write(html_content)
        print(f"\nSuccess! Polished interactive graph saved as '{output_filename}'.")
        print("Double-click or open 'graph_visualization.html' in your favorite web browser to view the dashboard.")
    except Exception as e:
        print(f"Failed to write HTML file: {e}")

if __name__ == "__main__":
    main()
