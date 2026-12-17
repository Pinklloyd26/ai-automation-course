# Workshop Part 2: AI-generated starting script (unreviewed, kept exactly as generated).
# Prompt and review: docs/06_ai_development_plan.md

# Import the requests library, which lets Python send HTTP requests to web APIs
import requests

# The TfL Unified API address for the status of three lines: Bakerloo, Lioness and Central
url = "https://api.tfl.gov.uk/Line/bakerloo,lioness,central/Status"

# Send a GET request to the API and store the reply
response = requests.get(url)

# Convert the JSON reply into Python objects (a list of dictionaries, one per line)
lines = response.json()

# Loop through each line in the reply
for line in lines:
    # Each line can have one or more statuses; take the first one's description
    status = line["lineStatuses"][0]["statusSeverityDescription"]
    # Print the line's name and its status, e.g. "Central: Good Service"
    print(f"{line['name']}: {status}")
