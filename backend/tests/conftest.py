import os

# Keep a developer's real backend/.env from changing test results.
os.environ["RELAY_TOKEN"] = ""
