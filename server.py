import os
import logging
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP, Context
from database import Neo4jDatabase

# Load environment variables from .env file
load_dotenv(override=True)

# Configure logging format and level
log_level = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=log_level,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("mcp_graphrag.server")

# Server Configuration
SERVER_NAME = os.getenv("MCP_SERVER_NAME", "GraphRAG Boilerplate Server")

@asynccontextmanager
async def app_lifespan(server: FastMCP):
    """
    Manages the lifecycle of the MCP server.
    Initializes the Neo4j database connection pool and vector search index on startup.
    """
    logger.info("Starting up MCP Server and initializing resources...")
    
    # Initialize database connection manager
    db = Neo4jDatabase()
    
    # Attempt connection setup on server startup
    try:
        await db.connect()
        # Initialize vector index synchronously via sync_driver
        db.init_vector_index()
    except Exception as e:
        logger.error(
            f"Failed to connect to Neo4j database or create vector index during startup: {str(e)}\n"
            "Server will start, but database connection checks may fail."
        )
    
    try:
        # Yield the instances to make them accessible in request context
        yield {"db": db}
    finally:
        # Graceful cleanup during shutdown
        logger.info("Shutting down MCP Server and cleaning up resources...")
        await db.close()

# Server Configuration
SERVER_NAME = os.getenv("MCP_SERVER_NAME", "GraphRAG Boilerplate Server")
PORT = int(os.getenv("PORT", "8080"))
HOST = os.getenv("HOST", "0.0.0.0")

# Instantiate FastMCP server with our custom lifespan context manager, host, and port
mcp = FastMCP(SERVER_NAME, lifespan=app_lifespan, host=HOST, port=PORT)

@mcp.tool()
async def get_graph_health(ctx: Context) -> str:
    """
    Checks the connectivity and credentials of the Neo4j graph database.
    Runs a simple Cypher test query: 'RETURN 1 AS test_val'

    Args:
        ctx: The MCP request context (automatically injected).

    Returns:
        A success or failure status message indicating health check results.
    """
    await ctx.info("Executing health check Cypher query...")
    
    # Retrieve the database manager from the lifespan context
    lifespan_ctx = ctx.request_context.lifespan_context
    db: Neo4jDatabase = lifespan_ctx.get("db")
    
    if not db:
        await ctx.error("Database connection instance not found in server lifespan.")
        return "ERROR: Database instance was not initialized properly during startup."

    try:
        # Run the test query
        query = "RETURN 1 AS test_val"
        records, summary = await db.execute_query(query)
        
        # Verify the returned records contain our expected result
        if records and records[0].get("test_val") == 1:
            await ctx.info("Health check query executed successfully.")
            return "SUCCESS: Connected to Neo4j database. Verification query returned 1."
        else:
            await ctx.error("Health check query returned unexpected results.")
            return f"ERROR: Query succeeded but returned unexpected value: {records}"
            
    except Exception as e:
        logger.error(f"Health check execution failed: {str(e)}")
        await ctx.error(f"Health check failed with error: {str(e)}")
        return f"FAILURE: Could not communicate with Neo4j. Error: {str(e)}"

@mcp.tool()
async def ingest_document(ctx: Context, document_name: str, content: str) -> str:
    """
    Ingests a raw document into the knowledge graph using SimpleKGPipeline.

    Args:
        ctx: The MCP request context (automatically injected).
        document_name: The name or identifier of the document (e.g., 'Project_Alpha.txt').
        content: The raw text content of the document.

    Returns:
        A text summary of the ingestion execution status.
    """
    await ctx.info(f"Received ingestion request for document: '{document_name}'")

    lifespan_ctx = ctx.request_context.lifespan_context
    db: Neo4jDatabase = lifespan_ctx.get("db")

    if not db:
        await ctx.error("Database connection not available.")
        return "ERROR: Database driver is not initialized."

    if not content.strip():
        await ctx.error("Ingestion request has empty content.")
        return "ERROR: Document content is empty."

    try:
        from neo4j_graphrag.llm.google_genai_llm import GeminiLLM
        from neo4j_graphrag.embeddings.google_genai import GeminiEmbedder
        from neo4j_graphrag.experimental.pipeline.kg_builder import SimpleKGPipeline

        await ctx.info(f"Initializing SimpleKGPipeline for '{document_name}'...")
        llm = GeminiLLM(model_name="gemini-2.5-flash")
        embedder = GeminiEmbedder(model="gemini-embedding-001")
        
        pipeline = SimpleKGPipeline(
            llm=llm,
            driver=db.sync_driver,
            embedder=embedder,
            from_file=False
        )

        await ctx.info(f"Ingesting text using SimpleKGPipeline...")
        await pipeline.run_async(
            text=content,
            document_metadata={"name": document_name}
        )
        
        success_msg = f"Successfully ingested document '{document_name}' into the Neo4j Knowledge Graph."
        await ctx.info(success_msg)
        return success_msg

    except Exception as e:
        error_msg = f"Failed to ingest document '{document_name}': {str(e)}"
        logger.error(error_msg)
        await ctx.error(error_msg)
        return f"FAILURE: {error_msg}"

@mcp.tool()
async def query_knowledge_base(ctx: Context, query: str) -> str:
    """
    Queries the Aventro Motors knowledge base for vehicle owner manuals, technical specifications, 
    pricing/variants, safety instructions, corporate history, dealership/service locations, 
    and general FAQs. Use this tool for any queries about Aventro vehicles (e.g. Aero, Swift, Zoom, 
    Glory, Grand, Bolt, Edge, Storm, Pulse, Spark) or customer care/maintenance procedures.

    Args:
        ctx: The MCP request context (automatically injected).
        query: The natural language search query.

    Returns:
        A formatted text string containing retrieved text chunks and graph relationships.
    """
    await ctx.info(f"Received query: '{query}'")

    lifespan_ctx = ctx.request_context.lifespan_context
    db: Neo4jDatabase = lifespan_ctx.get("db")

    if not db:
        await ctx.error("Database connection not available.")
        return "ERROR: Database driver is not initialized."

    try:
        import asyncio
        from neo4j_graphrag.embeddings.google_genai import GeminiEmbedder
        from neo4j_graphrag.retrievers import VectorCypherRetriever

        embedder = GeminiEmbedder(model="gemini-embedding-001")
        
        # Standard retriever query returning raw chunks, their source documents, and traversed entity relations
        retrieval_query = """
        MATCH (node)<-[:FROM_CHUNK]-(e:__Entity__)
        OPTIONAL MATCH (e)-[r:RELATED_TO]->(target:__Entity__)
        OPTIONAL MATCH (node)-[:FROM_DOCUMENT]->(doc:Document)
        RETURN node.text AS text, 
               coalesce(doc.name, "Unknown Document") AS source_document,
               collect(DISTINCT e.name + ' -> ' + target.name) AS relationships
        """

        await ctx.info("Initializing VectorCypherRetriever...")
        retriever = VectorCypherRetriever(
            driver=db.sync_driver,
            index_name="text_embeddings",
            embedder=embedder,
            retrieval_query=retrieval_query
        )

        await ctx.info("Executing retrieval search...")
        # Since retrieval is blocking, run in a separate thread to keep MCP server non-blocking
        search_results = await asyncio.to_thread(
            retriever.get_search_results,
            query_text=query,
            top_k=3
        )

        if not search_results.records:
            return "No matching context found in the knowledge graph."

        # Consolidate retrieved contexts
        contexts = []
        for idx, record in enumerate(search_results.records):
            text = record.get("text", "")
            doc_name = record.get("source_document", "Unknown Document")
            rels = record.get("relationships", [])
            rels_str = "\n".join(rels) if rels else "None"
            contexts.append(
                f"Result {idx + 1}:\n"
                f"=== Source Document ===\n{doc_name}\n"
                f"=== Text Chunk ===\n{text}\n"
                f"=== Connected Relationships ===\n{rels_str}"
            )


        response_text = "\n\n".join(contexts)
        await ctx.info(f"Retrieved {len(contexts)} relevant context subgraphs.")
        return response_text

    except Exception as e:
        error_msg = f"Failed to query knowledge base: {str(e)}"
        logger.error(error_msg)
        await ctx.error(error_msg)
        return f"FAILURE: {error_msg}"

if __name__ == "__main__":
    # Configure transport type dynamically (defaults to stdio for local development)
    transport_mode = os.getenv("MCP_TRANSPORT", "stdio").lower()

    if transport_mode in ("sse", "http", "streamable-http"):
        # Map "http" to "sse" to match FastMCP's expected transport names
        actual_transport = "sse" if transport_mode == "http" else transport_mode
        logger.info(f"Starting server in {actual_transport.upper()} mode on host {HOST}, port {PORT}...")
        mcp.run(transport=actual_transport)
    else:
        logger.info("Starting server in Standard Input/Output (stdio) mode...")
        mcp.run(transport="stdio")
