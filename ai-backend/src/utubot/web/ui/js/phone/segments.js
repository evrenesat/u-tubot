// The sentences of a spoken answer, played in order as the server makes them. Segment n+1 starts when n ends and is fetched
// while n plays. One audio element plays them all: the shell hears one start (at the first segment) and one end (after the last).

export function segmentsUrl(id) {
  return "/v1/me/research/" + encodeURIComponent(id) + "/speech/segments";
}

export function segmentUrl(id, index) {
  return segmentsUrl(id) + "/" + index;
}

// `load(view)` takes the segments route's answer ({ready, done}); `ended()` is the audio's end; `fail()` a playback error.
// `onFail` runs when the first segment cannot start (the caller falls back to the phone's voice); later failures end the playback.
export function createSegmentPlayer({ audio, id, onStart, onEnd, onFail = () => {}, prefetch = () => {} }) {
  let ready = [];
  let done = false;
  let playing = -1;
  let next = 0;
  let started = false;
  let finished = false;
  let warmed = -1;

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
    if (ready.includes(next)) {
      if (!started) {
        started = true;
        onStart();
      }
      playing = next;
      audio.src = segmentUrl(id, next);
      warm();
      Promise.resolve(audio.play()).catch(() => fail());
    } else if (done) finish();
  }

  function fail() {
    if (finished) return;
    if (!started) {
      finished = true;
      onFail();
      return;
    }
    audio.pause();
    finish();
  }

  return {
    load(view) {
      ready = Array.isArray(view.ready) ? view.ready.map(Number) : [];
      done = !!view.done;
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
