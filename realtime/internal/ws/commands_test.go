package ws_test

import (
	"testing"
	"time"

	"github.com/evrenesat/u-tubot/realtime/internal/config"
)

// The voice remote of UTB-1657: a spoken command on the phone acts on the TV that is playing.

func TestNextEpisodeGoesToTheScreenThatPlays(t *testing.T) {
	e := newEnv(t, nil, nil)
	s := twoScreenSetup(t, e, false, true)
	s.phone.send(map[string]any{"t": "say", "id": "n1", "text": "next episode"})
	cmd := s.bedroom.expect("command")
	if cmd["tool"] != "next_episode" || len(cmd["args"].(map[string]any)) != 0 {
		t.Fatal(cmd)
	}
	s.living.none(ofType("command"), 50*time.Millisecond)
	s.bedroom.ack(cmd["id"].(string), "received")
	s.bedroom.ack(cmd["id"].(string), "done")
	if out := s.phone.outcome("n1"); out["state"] != "ok" || out["tool"] != "next_episode" {
		t.Fatal(out)
	}
	e.hub.Wait()
	recs := e.py.recordsSnapshot()
	if len(recs) != 1 || recs[0].body["tool"] != "next_episode" || recs[0].body["outcome"] != "ok" {
		t.Fatal(recs)
	}
}

func TestASpokenSearchCarriesTheTerm(t *testing.T) {
	e := newEnv(t, nil, nil)
	s := twoScreenSetup(t, e, false, true)
	s.phone.send(map[string]any{"t": "say", "id": "q1", "text": "search youtube for dexter"})
	cmd := s.bedroom.expect("command")
	if cmd["tool"] != "search" {
		t.Fatal(cmd)
	}
	args := cmd["args"].(map[string]any)
	if args["query"] != "dexter" || args["source"] != "youtube" {
		t.Fatal(args)
	}
	s.bedroom.ack(cmd["id"].(string), "received")
	s.bedroom.ack(cmd["id"].(string), "done")
	s.phone.outcome("q1")

	// A search needs no video in focus, and a term alone carries no row.
	s.bedroom.send(playing(2, "v2", false))
	s.bedroom.sync()
	s.living.send(map[string]any{"t": "focus", "seq": 9, "screen": "browse", "video": nil, "playing": false})
	s.living.sync()
	s.phone.send(map[string]any{"t": "say", "id": "q2", "text": "find the office"})
	cmd = s.living.expect("command")
	args = cmd["args"].(map[string]any)
	if args["query"] != "the office" {
		t.Fatal(args)
	}
	if _, ok := args["source"]; ok {
		t.Fatal(args)
	}
	s.living.ack(cmd["id"].(string), "done")
	s.phone.outcome("q2")
	e.hub.Wait()
	if recs := e.py.recordsSnapshot(); len(recs) != 2 || recs[1].body["tool"] != "search" {
		t.Fatal(recs)
	}
}

func TestAnUnclearCommandChangesNothing(t *testing.T) {
	e := newEnv(t, nil, nil)
	s := twoScreenSetup(t, e, false, true)
	s.phone.send(map[string]any{"t": "say", "id": "u1", "text": "the weather in Prague"})
	if r := s.phone.expect("reply"); r["text"] != "I did not understand that" {
		t.Fatal(r)
	}
	if out := s.phone.outcome("u1"); out["state"] != "none" {
		t.Fatal(out)
	}
	s.living.none(ofType("command"), 50*time.Millisecond)
	s.bedroom.none(ofType("command"), 50*time.Millisecond)
}

// A screen that does not list the tool is told so, and the command never reaches it.
func TestACommandTheScreenCannotDoIsRefused(t *testing.T) {
	e := newEnv(t, nil, nil)
	e.py.add("utb_tv-token", "owner", "dev-tv", "Living room TV")
	e.py.add("utb_phone-token", "owner", "dev-phone", "Phone")
	screen, _ := e.connect("utb_tv-token", helloOpts{roles: []string{"screen"}, tools: []string{"play"}})
	screen.send(playing(1, "v1", true))
	screen.sync()
	phone := e.controller("utb_phone-token", "")
	phone.send(map[string]any{"t": "say", "id": "u2", "text": "next episode"})
	if r := phone.expect("reply"); r["text"] != "Living room TV cannot do that" {
		t.Fatal(r)
	}
	if out := phone.outcome("u2"); out["state"] != "refused" {
		t.Fatal(out)
	}
	screen.none(ofType("command"), 50*time.Millisecond)
}

// Consent comes first: a device that has not switched voice on never joins, so its words cannot reach a TV,
// and a TV whose voice is switched off is gone before the next command.
func TestACommandReachesTheTVOnlyWithConsent(t *testing.T) {
	e := newEnv(t, func(c *config.Config) { c.AuthCache = 200 * time.Millisecond }, nil)
	e.py.add("utb_tv-token", "owner", "dev-tv", "Living room TV")
	e.py.add("utb_phone-token", "owner", "dev-phone", "Phone")
	e.py.tokens["utb_nophone"] = fakeMe{user: "owner", device: "dev-phone2", name: "Phone 2", voiceFeature: true}
	screen := e.screen("utb_tv-token", "")
	screen.send(playing(1, "v1", true))
	screen.sync()

	d, _ := e.rawDial(nil)
	d.send(map[string]any{"t": "hello", "v": 1, "token": "utb_nophone", "roles": []string{"controller"}})
	if code := d.closedWith(); code != "voice_off" {
		t.Fatal(code)
	}

	phone := e.controller("utb_phone-token", "")
	phone.send(map[string]any{"t": "say", "id": "k1", "text": "next episode"})
	cmd := screen.expect("command")
	screen.ack(cmd["id"].(string), "done")
	phone.outcome("k1")

	e.py.edit("utb_tv-token", func(m *fakeMe) { m.on = false })
	if code := screen.closedWith(); code != "voice_off" {
		t.Fatal(code)
	}
	phone.send(map[string]any{"t": "say", "id": "k2", "text": "next episode"})
	if r := phone.expect("reply"); r["text"] != "The TV is not connected" {
		t.Fatal(r)
	}
	if out := phone.outcome("k2"); out["state"] != "offline" {
		t.Fatal(out)
	}
	screen.none(ofType("command"), 50*time.Millisecond)
}
