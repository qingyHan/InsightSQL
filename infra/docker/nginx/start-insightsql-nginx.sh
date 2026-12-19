#!/bin/sh
set -eu

template="/etc/nginx/templates/default.conf.template"
output="/etc/nginx/conf.d/default.conf"

escape_sed() {
  printf '%s' "$1" | sed 's/[\/&]/\\&/g'
}

server_name="${INSIGHTSQL_SERVER_NAME:-_}"
proxy_user_id="${INSIGHTSQL_PROXY_USER_ID:-demo-admin}"
proxy_user_role="${INSIGHTSQL_PROXY_USER_ROLE:-admin}"
proxy_tenant_id="${INSIGHTSQL_PROXY_TENANT_ID:-default}"
proxy_auth_secret="${INSIGHTSQL_PROXY_AUTH_SECRET:-}"

cp "$template" "$output"
sed -i "s/__SERVER_NAME__/$(escape_sed "$server_name")/g" "$output"

if [ -n "$proxy_auth_secret" ]; then
  sed -i "s/__PROXY_USER_ID__/$(escape_sed "$proxy_user_id")/g" "$output"
  sed -i "s/__PROXY_USER_ROLE__/$(escape_sed "$proxy_user_role")/g" "$output"
  sed -i "s/__PROXY_TENANT_ID__/$(escape_sed "$proxy_tenant_id")/g" "$output"
  sed -i "s/__PROXY_AUTH_SECRET__/$(escape_sed "$proxy_auth_secret")/g" "$output"
else
  # In local demo/hybrid mode, omit the entire trusted-proxy identity when no
  # shared secret is configured so the backend can use its explicit fallback.
  sed -i '/proxy_set_header X-InsightSQL-Proxy-/d' "$output"
fi

exec nginx -g 'daemon off;'
