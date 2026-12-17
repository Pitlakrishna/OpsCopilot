# Kubernetes Ingress & TLS Certificate Rotation (Synthetic)

## Section 1: Cert-Manager Automated Renewal
Production ingress controllers rely on cert-manager with Let's Encrypt ACME DNS-01 challenges. Certificates renew automatically 30 days prior to expiration, updating the `prod-ingress-tls` Kubernetes Secret without dropping active HTTP/2 connections.

## Section 2: Manual TLS Rotation Steps
If automated renewal fails due to DNS propagation delay, delete the pending CertificateRequest object, verify the Cloudflare API token secret in `cert-manager` namespace, and trigger `cmctl renew prod-ingress-tls -n ingress-nginx`. Confirm the new serial number using `openssl s_client -connect api.opscopilot.dev:443`.
