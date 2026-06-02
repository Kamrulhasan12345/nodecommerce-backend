// Neo4j schema initialisation for the demand forecasting system.
// These constraints and indexes mirror schema.py in packages/knowledge_graph.

// SKG — Seller Knowledge Graph constraints
CREATE CONSTRAINT seller_node_id IF NOT EXISTS
FOR (n:SellerNode) REQUIRE n.node_id IS UNIQUE;

CREATE CONSTRAINT product_id IF NOT EXISTS
FOR (n:Product) REQUIRE n.product_id IS UNIQUE;

CREATE CONSTRAINT intent_id IF NOT EXISTS
FOR (n:Intent) REQUIRE n.intent_id IS UNIQUE;

CREATE CONSTRAINT past_signal_id IF NOT EXISTS
FOR (n:PastSignal) REQUIRE n.signal_id IS UNIQUE;

CREATE CONSTRAINT seasonal_pattern_id IF NOT EXISTS
FOR (n:SeasonalPattern) REQUIRE n.pattern_id IS UNIQUE;

// EKG — Event Knowledge Graph constraints
CREATE CONSTRAINT event_node_id IF NOT EXISTS
FOR (n:EventNode) REQUIRE n.event_node_id IS UNIQUE;

CREATE CONSTRAINT region_cluster_id IF NOT EXISTS
FOR (n:RegionCluster) REQUIRE n.cluster_id IS UNIQUE;

CREATE CONSTRAINT impact_history_id IF NOT EXISTS
FOR (n:ImpactHistory) REQUIRE n.history_id IS UNIQUE;

// Indexes for performance
CREATE INDEX seller_node_district IF NOT EXISTS
FOR (n:SellerNode) ON (n.district);

CREATE INDEX seller_node_upazila IF NOT EXISTS
FOR (n:SellerNode) ON (n.upazila);

CREATE INDEX product_category IF NOT EXISTS
FOR (n:Product) ON (n.category);

CREATE INDEX event_node_dates IF NOT EXISTS
FOR (n:EventNode) ON (n.valid_from, n.valid_to);

CREATE INDEX event_node_type IF NOT EXISTS
FOR (n:EventNode) ON (n.event_type);
