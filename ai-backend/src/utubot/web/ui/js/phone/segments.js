// The sentences of a spoken answer, played in order as the server makes them (UTB-671-1 keeps each one as its own file).
// Sentence n+1 starts when n ends and is asked for while n plays. One audio element plays them all, so the page tells the
// shell one start (at the first sentence) and one end (after the last): the microphone does not reopen between sentences.

export function segmentsUrl(id) {
  return "/v1/me/research/" + encodeURIComponent(id) + "/speech/segments";
}

export function segmentUrl(id, index) {
  return segmentsUrl(id) + "/" + index;
}

// `load(view)` takes the answer of the segments route (`{count, ready, done, state}`), `ended()` the audio element's end
// and `fail()` a playback error. `onStart` runs once when the first sentence begins and `onEnd` once after the last one,
// after `stop()` or after a failure the listener already heard; `onFail` runs instead of both when the first sentence
// cannot play, so the caller can read the whole answer in its own voice.
export function createSegmentPlayer({ audio, id, onStart, onEnd, onFail = () => {}, prefetch = () => {} }) {
  let ready = [];
  let done = false;
  let playing = -1;
  let next = 0;
  let started = false;
  let heard = false;
  let finished = false;
  let warmed = -1;

  // The sentence after the one playing is asked for while it plays: the route sends `max-age`, so the element finds it cached.
  function warm() {
    const target = playing >= 0 ? playing + 1 : next;
    if (target > warmed && ready.includes(target)) {
      warmed = target;
      prefetch(segmentUrl(id, target));
    }
  }

  function finish() {
    if (finished) return;
    finished = true;
    playing = -1;
    if (started) onEnd();
  }

  function pump() {
    if (finished || playing >= 0) return;
    if (!ready.includes(next)) {
      if (done) finish();
      return;
    }
    if (!started) {
      started = true;
      onStart();
    }
    playing = next;
    audio.src = segmentUrl(id, next);
    warm();
    Promise.resolve()
      .then(() => audio.play())
      .then(
        () => {
          heard = true;
        },
        () => fail(),
      );
  }

  function fail() {
    if (finished) return;
    if (heard) {
      audio.pause();
      finish();
      return;
    }
    finished = true;
    onFail();
  }

  return {
    load(view) {
      ready = Array.isArray(view && view.ready) ? view.ready.map(Number) : [];
      done = !!(view && view.done);
      warm();
      pump();
    },
    ended() {
      if (finished || playing < 0) return;
      next = playing + 1;
      playing = -1;
      pump();
    },
    fail,
    stop() {
      if (finished) return;
      audio.pause();
      finish();
    },
    started: () => started,
    finished: () => finished,
  };
}