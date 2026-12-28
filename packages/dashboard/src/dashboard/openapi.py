"""Print the API's schema: python -m dashboard.openapi"""

import json

from dashboard.app import create_app
from dashboard.job_store import JobStore

if __name__ == "__main__":
    print(json.dumps(create_app(JobStore([])).openapi(), indent=2))
