"""Cypher schema constraints and indexes (programmatic use)."""



SCHEMA_CYPHER = """

CREATE CONSTRAINT seller_node_id IF NOT EXISTS

FOR (n:SellerNode) REQUIRE n.node_id IS UNIQUE;



CREATE CONSTRAINT product_id IF NOT EXISTS

FOR (n:Product) REQUIRE n.product_id IS UNIQUE;



CREATE CONSTRAINT intent_id IF NOT EXISTS

FOR (n:Intent) REQUIRE n.intent_id IS UNIQUE;



CREATE CONSTRAINT past_signal_id IF NOT EXISTS

FOR (n:PastSignal) REQUIRE n.signal_id IS UNIQUE;



CREATE CONSTRAINT event_node_id IF NOT EXISTS

FOR (n:EventNode) REQUIRE n.event_node_id IS UNIQUE;



CREATE CONSTRAINT region_cluster_id IF NOT EXISTS

FOR (n:RegionCluster) REQUIRE n.cluster_id IS UNIQUE;



CREATE INDEX seller_node_district IF NOT EXISTS

FOR (n:SellerNode) ON (n.district);



CREATE INDEX event_node_dates IF NOT EXISTS

FOR (n:EventNode) ON (n.valid_from, n.valid_to);

"""
