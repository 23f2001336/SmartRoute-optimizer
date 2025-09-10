import os
import pandas as pd
from geopy.distance import geodesic
from sklearn.cluster import KMeans

# Load data
file_path = "SmartRoute Optimizer.xlsx"
shipments_df = pd.read_excel(file_path, sheet_name="Shipments_Data")
vehicles_df = pd.read_excel(file_path, sheet_name="Vehicle_Information")

# Warehouse location
warehouse_location = (19.075887, 72.877911)

print("⏳ Optimizing trips... Please wait.")

def calculate_geodesic_distance(lat, lon):
    """Calculate geodesic distance from warehouse."""
    return geodesic(warehouse_location, (lat, lon)).km

# Step 1: Cluster shipments to group nearby deliveries
def cluster_shipments(shipments, num_clusters=5):
    """Clusters shipments to optimize trip grouping."""
    if shipments.empty:
        return shipments

    locations = shipments[["Latitude", "Longitude"]].values
    n_clusters = min(num_clusters, len(shipments)) if len(shipments) > 1 else 1
    kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
    shipments = shipments.copy()
    shipments["Cluster"] = kmeans.fit_predict(locations)
    return shipments

# Step 2: Assign vehicles efficiently
def assign_vehicles_with_metrics(shipments_df, vehicles_df, time_slot_duration):
    trips = []
    trip_id = 1
    remaining_shipments = shipments_df.copy()

    # Sort vehicles based on priority (3W > 4W-EV > 4W)
    vehicles_df = vehicles_df.sort_values(by=["Vehicle Type"], ascending=[True])

    while not remaining_shipments.empty:
        assigned = False  # Flag to check if shipments were assigned in this iteration

        for _, vehicle in vehicles_df.iterrows():
            vehicle_type = vehicle["Vehicle Type"]
            capacity = int(vehicle["Shipments_Capacity"])
            max_radius = float(vehicle["Max Trip Radius (in KM)"]) if vehicle["Max Trip Radius (in KM)"] != "Any" else float('inf')

            trip_shipments = []
            total_distance = 0
            used_capacity = 0
            trip_time = 0
            time_slots = set()

            for idx, row in remaining_shipments.iterrows():
                distance = calculate_geodesic_distance(row.Latitude, row.Longitude)
                estimated_time = distance * 15  # Adjusted travel and delivery time

                if used_capacity < capacity:
                    if len(time_slots) < 2 or row["Delivery Timeslot"] in time_slots:
                        if total_distance + distance <= max_radius:
                            trip_shipments.append(row)
                            total_distance += distance
                            used_capacity += 1
                            trip_time += estimated_time
                            time_slots.add(row["Delivery Timeslot"])

            # If trip utilization is below 50%, try adding more shipments
            if used_capacity < (capacity * 0.5):
                additional_shipments = remaining_shipments[
                    (~remaining_shipments.index.isin([s.name for s in trip_shipments])) & 
                    (remaining_shipments["Delivery Timeslot"].isin(time_slots))
                ]

                for idx, row in additional_shipments.iterrows():
                    if used_capacity < capacity:
                        trip_shipments.append(row)
                        used_capacity += 1
                        total_distance += calculate_geodesic_distance(row.Latitude, row.Longitude)

            if trip_shipments and used_capacity >= (capacity * 0.5):  # Ensure minimum 50% utilization
                last_shipment = trip_shipments[-1]
                return_to_store_distance = calculate_geodesic_distance(last_shipment.Latitude, last_shipment.Longitude)
                mst_dist = total_distance + return_to_store_distance
                capacity_utilization = len(trip_shipments) / capacity
                time_utilization = trip_time / time_slot_duration
                distance_utilization = mst_dist / (max_radius * 2) if max_radius != 0 else 0

                trips.append({
                    "TRIP_ID": f"T{trip_id}",
                    "Shipments": trip_shipments,
                    "MST_DIST": round(mst_dist, 2),
                    "TRIP_TIME": round(trip_time, 2),
                    "Vehicle_Type": vehicle_type,
                    "CAPACITY_UTI": round(capacity_utilization, 2),
                    "TIME_UTI": round(time_utilization, 2),
                    "COV_UTI": round(distance_utilization, 2)
                })
                trip_id += 1

                remaining_shipments = remaining_shipments.drop([s.name for s in trip_shipments])
                assigned = True  # At least one trip was assigned

        # If no shipments were assigned, force assigning to a larger vehicle
        if not assigned:
            remaining_shipments["Force_Assign"] = True
            for _, vehicle in vehicles_df.iterrows():
                if vehicle["Vehicle Type"] == "4W":
                    max_radius = 10000  # Large enough to cover all
                    break

    return trips

# Process shipments with multi-slot optimization
output_data = []
time_slot_duration = 120  # Assume 2 hours per time slot

# Cluster shipments before assignment
clustered_shipments = cluster_shipments(shipments_df)

# Assign vehicles efficiently
trips = assign_vehicles_with_metrics(clustered_shipments, vehicles_df, time_slot_duration)

for trip in trips:
    for shipment in trip["Shipments"]:
        output_data.append([ 
            trip["TRIP_ID"],
            shipment["Shipment ID"],
            shipment["Latitude"],
            shipment["Longitude"],
            shipment["Delivery Timeslot"],
            len(trip["Shipments"]),
            trip["MST_DIST"],
            trip["TRIP_TIME"],
            trip["Vehicle_Type"],
            trip["CAPACITY_UTI"],
            trip["TIME_UTI"],
            trip["COV_UTI"]
        ])

# Save to Excel
output_file_path = "Optimized_Trips_With_Metrics.xlsx"
output_df = pd.DataFrame(output_data, columns=["TRIP_ID", "Shipment ID", "Latitude", "Longitude", "TIME SLOT", "Shipments", "MST_DIST", "TRIP_TIME", "Vehicle_Type", "CAPACITY_UTI", "TIME_UTI", "COV_UTI"])
output_df.to_excel(output_file_path, index=False)

print(f"✅ Optimized trips saved to {output_file_path}")
