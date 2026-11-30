FROM sample:1 AS build
RUN echo synthetic
FROM other:2
COPY --from=build /source /target
CMD ["echo", "synthetic"]
