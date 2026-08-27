# Shared proxy settings for every /api/* location block. Plain include (not
# a .template) -- these are nginx runtime variables ($host etc.), not
# container env vars, so no envsubst pass is needed or wanted here.
proxy_http_version 1.1;
proxy_set_header Host $host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header Connection "";
proxy_connect_timeout 10s;
proxy_send_timeout 60s;
proxy_read_timeout 60s;
proxy_redirect off;
