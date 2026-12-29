#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export PATH="${HOME}/.blood/bin:${PATH}"
: "${BLOOD_TOOLCHAIN:=0.0.26}"
blood build --release blood_redis.main -o ./blood-redis
echo "built ./blood-redis"
