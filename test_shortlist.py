from inspection_location import process_inspection_location
from inspector_filter import filter_inspectors

email_body = """
Vendor Location

12345 Alameda Trace Cir, Austin, TX 78727, USA

Contacts
"""

# Extract and geocode inspection location
inspection_location = process_inspection_location(email_body)

# Filter inspectors
shortlisted = filter_inspectors(
    inspection_location=inspection_location
)

# Save shortlist to CSV
output_file = "shortlisted_inspectors.csv"
shortlisted.to_csv(output_file, index=False)

print(f"Total shortlisted inspectors: {len(shortlisted)}")
print(f"CSV saved to: {output_file}")