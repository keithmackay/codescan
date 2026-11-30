# syntax=docker/dockerfile:1
FROM sample:latest AS build
USER root
RUN echo "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE"
FROM sample:1 AS final
COPY --from=build ["/artifact", "/app/artifact"]
ENTRYPOINT ["/app/artifact"]