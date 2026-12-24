#!/bin/sh
# The live server's tests, the way CI runs them (realtime/AGENTS.md): vet, then the race suite.
# Anything after the script's own arguments goes to `go test` (for example -run TestNextEpisode).
#
# go.mod names the toolchain the module needs. A host whose own go is older asks GOTOOLCHAIN=auto
# for it and, when nothing is cached and nothing can be fetched, the suite cannot start at all; this
# then runs it with a toolchain already in the module cache. GOTOOLCHAIN in the environment always
# wins, so CI and a host with the right go are unaffected.
set -eu
cd "$(dirname "$0")"

if [ -z "${GOTOOLCHAIN:-}" ] && ! go list ./... >/dev/null 2>&1; then
	# Asked for the toolchain go.mod names, the go on PATH cannot fetch it: look for one already cached.
	genv() { GOTOOLCHAIN=local go env "$1"; }
	platform="$(genv GOOS)-$(genv GOARCH)"
	for dir in "$(genv GOMODCACHE)"/golang.org/toolchain@*."$platform"; do
		[ -d "$dir" ] || continue
		tc=${dir##*toolchain@}
		tc=${tc#v0.0.1-}
		tc=${tc%."$platform"}
		if GOTOOLCHAIN="$tc" go list ./... >/dev/null 2>&1; then
			GOTOOLCHAIN="$tc"
			export GOTOOLCHAIN
			break
		fi
	done
fi

go vet ./...
go test -race -count=1 "$@" ./...