FROM chatter-world:dev
COPY --from=desktop-world:dev /opt/harness /opt/harness
ENV PYTHONPATH=/opt/harness
COPY . /tests/
