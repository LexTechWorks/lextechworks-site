#!/usr/bin/env python3
import os
import aws_cdk as cdk
from stacks.hosting import HostingStack

app = cdk.App()

# Hosting stack — S3 + CloudFront + ACM + Route53
# Change domain_name here when deploying for a different client.
HostingStack(
    app, "LexTechHostingStack",
    domain_name="lextechworks.com",
    env=cdk.Environment(
        account=os.getenv("CDK_DEFAULT_ACCOUNT"),
        region="us-east-1",
    ),
)

app.synth()
