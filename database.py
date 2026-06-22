import os
import logging
from typing import Any, Dict, List, Optional, Tuple
from neo4j import AsyncGraphDatabase, AsyncDriver, GraphDatabase, Driver
from neo4j.exceptions import ServiceUnavailable, AuthError

logger = logging.getLogger("mcp_graphrag.database")

class Neo4jDatabase:
    """
    Asynchronous connection manager for the Neo4j Graph Database.
    Handles driver initialization, connection pooling, and execution of Cypher queries.
    Also manages a synchronous driver connection for neo4j-graphrag package compatibility.
    """
    def __init__(
        self,
        uri: Optional[str] = None,
        user: Optional[str] = None,
        password: Optional[str] = None
    ):
        """
        Initializes the database configuration. Values default to environment variables
        if not explicitly provided.
        """
        self.uri = uri or os.getenv("NEO4J_URI")
        self.user = user or os.getenv("NEO4J_USER")
        self.password = password or os.getenv("NEO4J_PASSWORD")
        self._driver: Optional[AsyncDriver] = None
        self._sync_driver: Optional[Driver] = None

        # Basic validation
        if not self.uri:
            raise ValueError("Neo4j URI is required. Set NEO4J_URI in environment variables.")
        if not self.user:
            raise ValueError("Neo4j username is required. Set NEO4J_USER in environment variables.")
        if not self.password:
            raise ValueError("Neo4j password is required. Set NEO4J_PASSWORD in environment variables.")

    async def connect(self) -> None:
        """
        Asynchronously creates the Neo4j driver and verifies credentials and connectivity.
        Also creates the synchronous driver for GraphRAG package compatibility.
        Fails fast if credentials or URI are incorrect.
        """
        if self._driver is not None:
            logger.warning("Neo4j driver connection is already active.")
            return

        try:
            logger.info(f"Connecting to Neo4j database (async) at: {self.uri}")
            self._driver = AsyncGraphDatabase.driver(
                self.uri,
                auth=(self.user, self.password)
            )
            # Verify connectivity to validate credentials and network configuration
            await self._driver.verify_connectivity()
            logger.info("Successfully connected to Neo4j (async) and verified connection.")
        except AuthError as auth_err:
            logger.error(f"Neo4j Authentication Error: Please check credentials. Details: {auth_err}")
            await self.close()
            raise
        except ServiceUnavailable as svc_err:
            logger.error(f"Neo4j Service Unavailable: Ensure the cluster/server is reachable. Details: {svc_err}")
            await self.close()
            raise
        except Exception as e:
            logger.error(f"Unexpected error establishing Neo4j async connection: {str(e)}")
            await self.close()
            raise

        try:
            logger.info(f"Connecting to Neo4j database (sync) at: {self.uri}")
            self._sync_driver = GraphDatabase.driver(
                self.uri,
                auth=(self.user, self.password)
            )
            # Sync driver verification is blocking
            self._sync_driver.verify_connectivity()
            logger.info("Successfully connected to Neo4j (sync) and verified connection.")
        except Exception as e:
            logger.error(f"Unexpected error establishing Neo4j sync connection: {str(e)}")
            await self.close()
            raise

    async def close(self) -> None:
        """
        Asynchronously shuts down all driver instances, closing all pooled connections.
        """
        if self._driver:
            logger.info("Closing Neo4j async driver connection pool...")
            try:
                await self._driver.close()
                logger.info("Neo4j async driver successfully closed.")
            except Exception as e:
                logger.error(f"Failed to cleanly close Neo4j async driver: {str(e)}")
            finally:
                self._driver = None

        if self._sync_driver:
            logger.info("Closing Neo4j sync driver connection pool...")
            try:
                self._sync_driver.close()
                logger.info("Neo4j sync driver successfully closed.")
            except Exception as e:
                logger.error(f"Failed to cleanly close Neo4j sync driver: {str(e)}")
            finally:
                self._sync_driver = None

    async def execute_query(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
        database: Optional[str] = None
    ) -> Tuple[List[Dict[str, Any]], Any]:
        """
        Executes a Cypher query asynchronously.
        Uses execute_query, which handles session borrowing and connection lifecycle.

        Args:
            query: The Cypher query string to execute.
            parameters: A dictionary of key-value parameters for the query.
            database: Optional name of target database (defaults to the default database).

        Returns:
            A tuple of (records_as_dicts, result_summary).
        """
        if not self._driver:
            raise RuntimeError("Neo4jDatabase is not connected. Call connect() first.")

        parameters = parameters or {}
        try:
            # Execute query using the driver's connection-pooled query runner
            # We unpack records (list of Record objects), summary (ResultSummary), and keys
            records, summary, _ = await self._driver.execute_query(
                query,
                parameters_=parameters,
                database_=database
            )
            # Convert record objects to simple python dictionaries for easier consumption
            serialized_records = [dict(record) for record in records]
            return serialized_records, summary

        except Exception as e:
            logger.error(
                f"Error executing Cypher query:\n"
                f"Query: {query}\n"
                f"Params: {parameters}\n"
                f"Error: {str(e)}"
            )
            raise

    async def merge_graph_data(
        self,
        entities: List[Dict[str, Any]],
        relationships: List[Dict[str, Any]],
        document_name: str
    ) -> None:
        """
        Idempotently inserts/merges a document node, entity nodes, document-entity links,
        and entity-entity relationships into the Neo4j Knowledge Graph.
        """
        if not self._driver:
            raise RuntimeError("Neo4jDatabase is not connected. Call connect() first.")

        try:
            # 1. Merge Document Node
            doc_query = (
                "MERGE (d:Document {name: $document_name})\n"
                "ON CREATE SET d.timestamp = datetime()\n"
                "ON MATCH SET d.timestamp = datetime()"
            )
            await self.execute_query(doc_query, {"document_name": document_name})
            logger.info(f"Merged Document node (with timestamp): {document_name}")
            
            # 2. Merge Entities and Link to Document
            if entities:
                ent_query = (
                    "MATCH (d:Document {name: $document_name})\n"
                    "UNWIND $entities AS ent\n"
                    "MERGE (e:Entity {name: ent.name})\n"
                    "ON CREATE SET e.type = ent.type, e.description = ent.description\n"
                    "ON MATCH SET e.type = coalesce(e.type, ent.type), e.description = coalesce(e.description, ent.description)\n"
                    "MERGE (d)-[:MENTIONS]->(e)"
                )
                await self.execute_query(ent_query, {
                    "document_name": document_name,
                    "entities": entities
                })
                logger.info(f"Merged {len(entities)} Entities and linked to Document: {document_name}")
            
            # 3. Merge Entity-to-Entity Relationships
            if relationships:
                rel_query = (
                    "UNWIND $relationships AS rel\n"
                    "MERGE (source:Entity {name: rel.source})\n"
                    "MERGE (target:Entity {name: rel.target})\n"
                    "MERGE (source)-[r:RELATED_TO {type: rel.type}]->(target)\n"
                    "ON CREATE SET r.description = rel.description\n"
                    "ON MATCH SET r.description = coalesce(r.description, rel.description)"
                )
                await self.execute_query(rel_query, {
                    "relationships": relationships
                })
                logger.info(f"Merged {len(relationships)} Relationships between Entities.")
                
            logger.info(f"Successfully finished merging graph data for document '{document_name}' to Neo4j.")

        except Exception as e:
            logger.error(f"Failed to merge graph data for document '{document_name}': {str(e)}")
            raise

    @property
    def sync_driver(self) -> Driver:
        """
        Returns the active synchronous Neo4j driver.
        """
        if not self._sync_driver:
            raise RuntimeError("Neo4jDatabase is not connected. Call connect() first.")
        return self._sync_driver

    def init_vector_index(self) -> None:
        """
        Creates a vector index for Chunk nodes if it does not already exist.
        This runs synchronously using the sync driver.
        """
        if not self._sync_driver:
            raise RuntimeError("Neo4jDatabase is not connected. Call connect() first.")

        from neo4j_graphrag.indexes import create_vector_index
        from neo4j.exceptions import DatabaseError

        logger.info("Initializing Neo4j Vector Index 'text_embeddings' for label 'Chunk'...")
        try:
            create_vector_index(
                self._sync_driver,
                name="text_embeddings",
                label="Chunk",
                embedding_property="embedding",
                dimensions=768,  # Default for Google gemini-embedding-001 / text-embedding-004
                similarity_fn="cosine"
            )
            logger.info("Successfully created Vector Index 'text_embeddings'.")
        except DatabaseError as e:
            if "already exists" in str(e).lower() or "EquivalentSchemaRuleViolation" in str(e):
                logger.info("Vector Index 'text_embeddings' already exists or is equivalent. Skipping creation.")
            else:
                logger.error(f"Failed to create Vector Index: {str(e)}")
                raise
        except Exception as e:
            logger.warning(f"Unexpected outcome when verifying Vector Index: {str(e)}")

