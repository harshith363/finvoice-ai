import argparse
import sys
from importlib.metadata import version

from .agent import make_agent


def main():
    parser = argparse.ArgumentParser(description="Deploy FinVoice review to Agent Runtime.")
    parser.add_argument("--project", required=True)
    parser.add_argument("--region", default="asia-south1")
    parser.add_argument("--staging-bucket", required=True, help="An existing gs:// bucket in the project")
    args = parser.parse_args()
    if not args.staging_bucket.startswith("gs://"):
        parser.error("--staging-bucket must be a gs:// URI")

    import agentplatform
    import vertexai
    from vertexai import types

    vertexai.init(project=args.project, location=args.region)
    client = agentplatform.Client(project=args.project, location=args.region)
    agent = client.agent_engines.create(
        agent=make_agent(),
        config={
            "display_name": "FinVoice Portfolio Review",
            "description": "Validate recorded bond purchases and review a seeded portfolio against FinVoice demo policies.",
            "staging_bucket": args.staging_bucket,
            "extra_packages": ["./finvoice"],
            "requirements": [
                f"google-cloud-aiplatform[agent_engines,adk]=={version('google-cloud-aiplatform')}",
                f"google-adk=={version('google-adk')}",
                f"cloudpickle=={version('cloudpickle')}",
                f"pydantic=={version('pydantic')}",
                "tzdata",
            ],
            "python_version": f"{sys.version_info.major}.{sys.version_info.minor}",
            "identity_type": types.IdentityType.AGENT_IDENTITY,
            "min_instances": 0,
            "max_instances": 1,
        },
    )
    print(agent.api_resource.name)


if __name__ == "__main__":
    main()
