docker exec neo4j cp /var/lib/neo4j/labs/apoc-2026.04.0-core.jar /plugins/
docker exec neo4j cp /var/lib/neo4j/products/neo4j-graph-data-science-2026.04.0.jar /plugins/
docker restart neo4j