# Host is passed on / echoed on purpose: the site name is not known in advance, and the application
# never builds links or makes decisions from it. The redirect only sends a browser to the name it asked for.
# Locations shared by the development (HTTP) and production (HTTPS) servers.
    server_tokens off;
    client_max_body_size 20m;   # image uploads; video uploads get their own location later

    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy no-referrer always;

    location /api/ {
        proxy_pass http://anpr_api;
        # nosemgrep: generic.nginx.security.request-host-used.request-host-used
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        # Overwrite, never append: the API trusts this header for login rate limiting and audit entries.
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Request-ID $request_id;
        proxy_read_timeout 60s;
    }

    location ~ ^/(docs|redoc)$ {
        proxy_pass http://anpr_api;
        # nosemgrep: generic.nginx.security.request-host-used.request-host-used
        proxy_set_header Host $host;
    }

    location / {
        proxy_pass http://anpr_web;
        # nosemgrep: generic.nginx.security.request-host-used.request-host-used
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
