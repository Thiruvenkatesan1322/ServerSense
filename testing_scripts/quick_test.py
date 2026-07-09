from vector_db_service import NmonVectorDB

# Initialize
vdb = NmonVectorDB()

# Get all collections
print("Collections:")
collections = vdb.client.list_collections()
for coll in collections:
    print(f"  {coll.name}: {coll.count()} items")

# Try to query incidents directly
incidents_coll = vdb.client.get_collection("incidents")
print(f"\nIncidents collection count: {incidents_coll.count()}")

if incidents_coll.count() > 0:
    all_incidents = incidents_coll.get()
    print(f"\nAll incidents: {len(all_incidents['ids'])}")
    for i, inc_id in enumerate(all_incidents['ids']):
        print(f"  {inc_id}: {all_incidents['metadatas'][i].get('incident_type', 'N/A')}")
