ARG BUILD_FROM
FROM ${BUILD_FROM}

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# viewer_messages/ is copied in by `python -m tools.addon_bundle` (not kept in git here)
COPY viewer_messages /app/viewer_messages
COPY run.sh /run.sh
RUN chmod a+x /run.sh

WORKDIR /app
CMD [ "/run.sh" ]
