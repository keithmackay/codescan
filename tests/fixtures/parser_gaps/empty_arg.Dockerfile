# Synthetic fixture: an ARG with an empty default is valid Dockerfile syntax.
ARG IMAGE_MIRROR=
ARG BASE_TAG=3.20
FROM ${IMAGE_MIRROR}alpine:${BASE_TAG}
RUN apk add --no-cache ca-certificates
USER 10001
