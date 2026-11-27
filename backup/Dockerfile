FROM postgres:16-alpine
RUN apk add --no-cache aws-cli
COPY backup.sh /usr/local/bin/backup.sh
USER 70
ENTRYPOINT ["/usr/local/bin/backup.sh"]
