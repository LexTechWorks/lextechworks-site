from aws_cdk import (
    Stack,
    RemovalPolicy,
    CfnOutput,
    Fn,
    aws_s3 as s3,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_certificatemanager as acm,
    aws_route53 as route53,
    aws_route53_targets as targets,
)
from constructs import Construct


class HostingStack(Stack):
    """
    Creates the full static site hosting infrastructure:
    Route53 → ACM Certificate → S3 Bucket → CloudFront → DNS Records

    Parameters
    ----------
    domain_name : str
        Root domain (e.g. "lextechworks.com"). www is handled automatically.
    """

    def __init__(self, scope: Construct, construct_id: str, domain_name: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # --- DNS ---
        # Creates the hosted zone in Route53.
        # After deploy, copy the 4 nameservers from the output and paste them
        # into GoDaddy to delegate DNS control to AWS.
        hosted_zone = route53.HostedZone(
            self, "HostedZone",
            zone_name=domain_name,
        )

        # --- SSL Certificate ---
        # Free certificate covering apex and www.
        # CDK will automatically create DNS validation records in Route53,
        # so no manual steps are needed — ACM validates itself.
        certificate = acm.Certificate(
            self, "Certificate",
            domain_name=domain_name,
            subject_alternative_names=[f"www.{domain_name}"],
            validation=acm.CertificateValidation.from_dns(hosted_zone),
        )

        # --- S3 Bucket ---
        # Private bucket — no public access allowed.
        # Only CloudFront (via OAC below) is allowed to read objects.
        # versioned=True keeps previous file versions, useful for rollbacks.
        # DESTROY + auto_delete_objects makes teardown clean (great for demos/clients).
        bucket = s3.Bucket(
            self, "SiteBucket",
            bucket_name=domain_name,
            versioned=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        # --- Origin Access Control ---
        # OAC is the modern replacement for OAI (Origin Access Identity).
        # It signs requests from CloudFront to S3 using SigV4,
        # so S3 can verify the request really came from this distribution.
        oac = cloudfront.S3OriginAccessControl(
            self, "OAC",
            signing=cloudfront.Signing.SIGV4_NO_OVERRIDE,
        )

        # --- CloudFront Distribution ---
        # Global CDN that serves the site over HTTPS.
        # - REDIRECT_TO_HTTPS: any http:// request is redirected to https://
        # - CACHING_OPTIMIZED: standard cache policy, good for static assets
        # - default_root_object: serves index.html when "/" is requested
        # - error_responses: 404s fall back to index.html (safe for static sites)
        distribution = cloudfront.Distribution(
            self, "Distribution",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(
                    bucket,
                    origin_access_control=oac,
                ),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cloudfront.CachePolicy.CACHING_OPTIMIZED,
            ),
            domain_names=[domain_name, f"www.{domain_name}"],
            certificate=certificate,
            default_root_object="index.html",
            error_responses=[
                cloudfront.ErrorResponse(
                    http_status=404,
                    response_http_status=200,
                    response_page_path="/index.html",
                )
            ],
        )

        # --- DNS Records ---
        # A records (alias) pointing apex and www to CloudFront.
        # Alias records are free in Route53 and have no TTL limitations.
        route53.ARecord(
            self, "ApexRecord",
            zone=hosted_zone,
            target=route53.RecordTarget.from_alias(
                targets.CloudFrontTarget(distribution)
            ),
        )

        route53.ARecord(
            self, "WwwRecord",
            zone=hosted_zone,
            record_name="www",
            target=route53.RecordTarget.from_alias(
                targets.CloudFrontTarget(distribution)
            ),
        )

        # --- Outputs ---
        # Printed at the end of every `cdk deploy`.
        # NameServers: paste these into GoDaddy after first deploy.
        # BucketName: used by Jenkins to sync site files.
        # DistributionId: used by Jenkins to invalidate CloudFront cache after deploy.
        CfnOutput(self, "NameServers",
            # Fn.join is required here because hosted_zone_name_servers is a CDK token,
            # not a real Python list — it only resolves at CloudFormation deploy time.
            value=Fn.join(", ", hosted_zone.hosted_zone_name_servers),
            description="Paste these 4 nameservers into GoDaddy to delegate DNS to AWS",
        )

        CfnOutput(self, "BucketName",
            value=bucket.bucket_name,
            description="S3 bucket name — used by Jenkins to upload site files",
        )

        CfnOutput(self, "DistributionId",
            value=distribution.distribution_id,
            description="CloudFront distribution ID — used by Jenkins to invalidate cache",
        )

        CfnOutput(self, "SiteUrl",
            value=f"https://{domain_name}",
            description="Public URL of the site",
        )
