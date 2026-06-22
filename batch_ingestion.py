import os
import sys
import asyncio
import logging
from dotenv import load_dotenv

# Import custom database wrapper and official GraphRAG components
from database import Neo4jDatabase
from neo4j_graphrag.experimental.pipeline.kg_builder import SimpleKGPipeline

# Setup logging formats
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("batch_ingestion")

def extract_text_from_file(file_path: str) -> str:
    """
    Extracts text content from local files. Supports .txt, .md, and .pdf formats.
    """
    ext = os.path.splitext(file_path)[1].lower()
    
    if ext in (".txt", ".md"):
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
            
    elif ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            logger.critical("The 'pypdf' package is missing. Please run 'pip install pypdf' to enable PDF ingestion.")
            raise RuntimeError("Missing required dependency: pypdf")
            
        reader = PdfReader(file_path)
        extracted_text = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                extracted_text.append(page_text)
        return "\n".join(extracted_text)
        
    else:
        raise ValueError(f"Unsupported file format: {ext}")

async def ingest_single_file(file_path: str, pipeline: SimpleKGPipeline) -> bool:
    """
    Runs text extraction, invokes the SimpleKGPipeline, and saves nodes/edges to Neo4j.
    Supports a retry loop to handle Gemini rate limits (429) gracefully.
    """
    file_name = os.path.basename(file_path)
    logger.info(f"==================================================")
    logger.info(f"Processing document: '{file_name}'")
    logger.info(f"==================================================")
    
    try:
        # 1. Parse file content
        content = extract_text_from_file(file_path)
        if not content.strip():
            logger.warning(f"Skipping '{file_name}': File is empty.")
            return False
            
        # 2. Run SimpleKGPipeline with a retry loop for rate limiting
        logger.info(f"[{file_name}] Ingesting document text using SimpleKGPipeline...")
        max_retries = 3
        retry_delay = 60  # seconds
        
        for attempt in range(max_retries):
            try:
                await pipeline.run_async(
                    text=content,
                    document_metadata={"name": file_name}
                )
                logger.info(f"[{file_name}] Ingestion complete.")
                return True
            except Exception as e:
                err_str = str(e).lower()
                # Check for rate limiting / resource exhaustion / retry errors
                if any(x in err_str for x in ["429", "resource_exhausted", "rate limit", "retryerror"]):
                    if attempt < max_retries - 1:
                        logger.warning(
                            f"[{file_name}] Rate limit or retry error hit (attempt {attempt + 1}/{max_retries}). "
                            f"Waiting {retry_delay} seconds for quota reset..."
                        )
                        await asyncio.sleep(retry_delay)
                    else:
                        logger.error(f"[{file_name}] Failed after {max_retries} attempts due to rate limits: {e}")
                        return False
                else:
                    logger.error(f"[{file_name}] Non-rate-limit error: {e}")
                    return False
                    
    except Exception as e:
        logger.error(f"Failed to process '{file_name}': {str(e)}")
        return False


async def main():
    # Load environment variables
    load_dotenv(override=True)
    
    gemini_key = os.getenv("GEMINI_API_KEY")
    neo4j_uri = os.getenv("NEO4J_URI")
    neo4j_user = os.getenv("NEO4J_USER")
    neo4j_pwd = os.getenv("NEO4J_PASSWORD")
    
    if not all([gemini_key, neo4j_uri, neo4j_user, neo4j_pwd]):
        logger.critical(
            "Configuration missing in .env. "
            "Please ensure GEMINI_API_KEY, NEO4J_URI, NEO4J_USER, and NEO4J_PASSWORD are set."
        )
        sys.exit(1)
        
    # Get target directory from CLI arguments or use default 'data' folder
    target_dir = "data"
    if len(sys.argv) > 1:
        target_dir = sys.argv[1]
        
    if not os.path.exists(target_dir):
        logger.info(f"Target folder '{target_dir}' not found. Creating directory...")
        os.makedirs(target_dir)
        print(f"\n[Action Required] Please copy your procedures, policies, and job descriptions into the newly created '{target_dir}' folder and run this script again.")
        return
        
    # Scan folder for supported files
    supported_formats = (".txt", ".md", ".pdf")
    files_to_ingest = [
        os.path.join(target_dir, f)
        for f in os.listdir(target_dir)
        if os.path.isfile(os.path.join(target_dir, f)) and f.lower().endswith(supported_formats)
    ]
    
    if not files_to_ingest:
        logger.info(f"No documents (.txt, .md, .pdf) found inside '{target_dir}' folder. Please place documents there to process.")
        return
        
    logger.info(f"Found {len(files_to_ingest)} documents inside target folder '{target_dir}'. Starting batch ingestion...")
    
    # Initialize connection pools
    db = Neo4jDatabase(uri=neo4j_uri, user=neo4j_user, password=neo4j_pwd)
    
    try:
        await db.connect()
    except Exception as e:
        logger.critical(f"Failed to connect to Neo4j: {str(e)}")
        sys.exit(1)
        
    # Verify and create vector index on Startup
    try:
        db.init_vector_index()
    except Exception as e:
        logger.warning(f"Could not verify or create vector index: {str(e)}")
        
    # Initialize official GraphRAG LLM & Embedder integration classes
    from neo4j_graphrag.llm.google_genai_llm import GeminiLLM
    from neo4j_graphrag.embeddings.google_genai import GeminiEmbedder
    
    llm = GeminiLLM(model_name="gemini-2.5-flash")
    embedder = GeminiEmbedder(model="gemini-embedding-001")
    
    # Initialize the official SimpleKGPipeline
    pipeline = SimpleKGPipeline(
        llm=llm,
        driver=db.sync_driver,
        embedder=embedder,
        from_file=False
    )
    
    # Ingest documents sequentially to respect API quotas and rate limits
    success_count = 0
    for file_path in files_to_ingest:
        file_name = os.path.basename(file_path)
        
        # 1. Skip already ingested documents to save API tokens
        try:
            check_query = "MATCH (d:Document {name: $name}) RETURN count(d) > 0 AS exists"
            records, _ = await db.execute_query(check_query, {"name": file_name})
            if records and records[0]["exists"]:
                logger.info(f"Skipping '{file_name}': Already ingested in Neo4j.")
                success_count += 1
                continue
        except Exception as e:
            logger.warning(f"Could not verify if '{file_name}' exists in database: {e}")

        # 2. Ingest document
        success = await ingest_single_file(file_path, pipeline)
        if success:
            success_count += 1
            # Add a safety delay between files to prevent rate-limiting on Gemini Free tiers
            await asyncio.sleep(5)
            
    logger.info(f"=================================================================================")
    logger.info(f"Batch Ingestion Complete: Successfully verified/loaded {success_count}/{len(files_to_ingest)} files.")
    logger.info(f"=================================================================================")
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
