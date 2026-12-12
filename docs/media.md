# Approved images

Set MEDIA_BUCKET to a private versioned S3 bucket and MEDIA_CDN to its HTTPS distribution origin without a trailing slash. Allow the application origin to POST via S3 CORS. Enable GuardDuty Malware Protection for S3 on quarantine/ with result tags. Expire all quarantine versions after one day. Block public access and require TLS. Allow only the scanner to tag source versions. Grant the API PutObject on quarantine/ and approved/, GetObjectVersion and GetObjectVersionTagging on quarantine/, head access on both prefixes, and Rekognition DetectModerationLabels. Allow the CDN origin identity read access only to approved/. Keep all credentials in the runtime role.

A verified seller requests a five-minute form from POST /v1/media/uploads with filename, mime and size, posts fields and file to S3, then calls POST /v1/media/approve with the key. A 409 indicates a pending scan. A clean version is decoded and normalized to JPEG. Review rejects labels at 60% confidence. Never direct the distribution to the quarantine prefix. The API accepts only generated approved paths belonging to the seller outside development. Development without a bucket retains manual links. The guest sandbox disables uploads.

Before launch verify CORS, rejected oversized files, mismatched bytes, quarantine tag permissions, malicious samples using the scanner vendor's approved procedure, moderation thresholds, and CDN isolation in staging.

## Local seller photos

The private beta sets LOCAL_PHOTO_DIR to /data/photos and mounts a named volume. Use Sell after signing in as a verified seller. Pick up to ten JPEG, PNG or WebP still images. Each must be 5 MB or less and no more than 16 megapixels. Choose a cover, remove unwanted photos, save the draft and publish. Photos are visible to anyone with their local image URL. Removing one from a draft detaches it but does not delete a file that might be shared by another listing.

In development with a local directory and no cloud bucket the upload form endpoint returns local=true. Send a multipart POST with one file field to /v1/media/local using the seller bearer token. Use the returned relative URL in image_urls. The API normalizes image bytes and checks ownership for local paths. This mode has no malware or classification service. Keep it on the private beta. The guest API does not expose these routes.

The native app uses the same API contract and dark VTRON component styles implemented with React Native controls. Set EXPO_PUBLIC_API_URL to the private stack origin for seller access. The web and native galleries use the first image as the cover.
