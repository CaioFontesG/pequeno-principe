#!/bin/sh
set -eu
cd "$1"
rm -f "image-$2.tar.gz" .env.new .env.next cookies.new
