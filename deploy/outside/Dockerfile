FROM python:3.13-alpine
RUN apk add --no-cache openssl && mkdir -p /ca /keys
WORKDIR /outside
COPY server.py routes.py ./
EXPOSE 443 8080
CMD ["python", "-u", "server.py"]
