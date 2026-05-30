from __future__ import annotations

from neo4j import GraphDatabase

URI    = "bolt://localhost:7687"
N4JPWD = input("Neo4J Password: ")
AUTH   = ("neo4j", N4JPWD)

driver = GraphDatabase.driver(URI, auth=AUTH)
