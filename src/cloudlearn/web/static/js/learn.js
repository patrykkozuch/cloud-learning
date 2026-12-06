/* Knowledge module: questions, lesson flow, review sessions and exams (Alpine components). */
(function () {
  "use strict";
  const CL = window.CL;

  /* Turn the lesson's interactive block placeholders into Alpine components (runs before Alpine starts). */
  if (window.CL_LESSON) {
    document.querySelectorAll("[data-cl-block]").forEach(function (el) {
      const kind = el.dataset.clBlock, id = el.dataset.clId;
      const tpl = document.getElementById("tpl-" + kind);
      if (!tpl || !window.CL_LESSON.blocks[id]) return;
      el.classList.add("qblock");
      el.setAttribute("x-data", kind + "Block(" + JSON.stringify(id) + ")");
      el.appendChild(tpl.content.cloneNode(true));
    });
  }

  function typing(target) {
    return target && target.closest && target.closest("input, textarea, select, [contenteditable]");
  }

  /* One question (choice or typed answer). `store` holds answers/results and may be shared with a parent. */
  function makeQuestion(q, store, opts) {
    opts = opts || {};
    return {
      q: q, store: store, opts: opts, selected: [], text: "", locked: false, busy: false, startedAt: Date.now(),
      init: function () {
        const prev = store.answers && store.answers[q.id];
        if (Array.isArray(prev)) this.selected = prev.slice();
        else if (typeof prev === "string") this.text = prev;
        if (opts.keys) {
          const self = this;
          this._onKey = function (e) { self.onKey(e); };
          window.addEventListener("keydown", this._onKey);
        }
      },
      destroy: function () { if (this._onKey) window.removeEventListener("keydown", this._onKey); },
      get result() { return this.store.results ? this.store.results[this.q.id] || null : null; },
      get canSubmit() {
        if (this.q.type === "text") return this.text.trim().length > 0;
        return this.q.multi ? this.selected.length === this.q.pick : this.selected.length === 1;
      },
      isSolution: function (i) { return !!(this.result && this.result.solution && this.result.solution.indexOf(i) >= 0); },
      choiceClass: function (i) {
        const chosen = this.selected.indexOf(i) >= 0, r = this.result, cls = [];
        if (this.q.multi) cls.push("multi");
        if (!r) { if (chosen) cls.push("selected"); return cls.join(" "); }
        if (r.solution) { if (r.solution.indexOf(i) >= 0) cls.push("correct"); else if (chosen) cls.push("wrong"); }
        else if (chosen) cls.push(r.correct ? "correct" : "wrong");
        return cls.join(" ");
      },
      toggle: function (i) {
        if (this.result || this.locked) return;
        if (this.q.multi) {
          this.selected = this.selected.indexOf(i) >= 0 ? this.selected.filter(function (x) { return x !== i; }) : this.selected.concat([i]);
        } else {
          this.selected = [i];
        }
        this.sync();
      },
      sync: function () {
        if (!this.store.answers) this.store.answers = {};
        this.store.answers[this.q.id] = this.q.type === "text" ? this.text : this.selected.slice();
        this.$dispatch("cl-changed", { id: this.q.id, answer: this.store.answers[this.q.id] });
      },
      check: async function (confidence) {
        if (!this.canSubmit || this.busy || this.result) return;
        this.busy = true;
        const anchor = document.activeElement;
        const res = await CL.api("POST", "/api/answer", {
          item_id: this.q.id,
          answer: this.q.type === "text" ? this.text : this.selected,
          confidence: confidence || null,
          duration_ms: Math.min(Date.now() - this.startedAt, 3600000),
          context: this.opts.context || "lesson",
        });
        this.busy = false;
        if (!res) return;
        if (!this.store.results) this.store.results = {};
        this.store.results[this.q.id] = res;
        CL.reward(res.reward, anchor);
        this.$dispatch("cl-answered", { item: this.q, result: res, confidence: confidence });
      },
      onKey: function (e) {
        if (this.result || e.ctrlKey || e.metaKey || e.altKey) return;
        const inText = typing(e.target);
        if (e.key === "Enter") {
          if (inText && !e.target.closest(".text-answer")) return;
          if (!inText && e.target.closest("button, a")) return;
          e.preventDefault();
          this.check(this.opts.confidence ? (e.shiftKey ? "unsure" : "sure") : null);
          return;
        }
        if (inText || this.q.type === "text") return;
        let n = -1;
        if (/^[1-9]$/.test(e.key)) n = Number(e.key) - 1;
        else if (/^[a-i]$/i.test(e.key)) n = e.key.toLowerCase().charCodeAt(0) - 97;
        if (n >= 0 && n < this.q.choices.length) { e.preventDefault(); this.toggle(this.q.choices[n].index); }
      },
    };
  }

  document.addEventListener("alpine:init", function () {
    const Alpine = window.Alpine;
    Alpine.data("question", makeQuestion);

    /* ---------------------------------------------------------------- lesson blocks */
    Alpine.data("questionBlock", function (id) {
      return makeQuestion(window.CL_LESSON.blocks[id], { answers: {}, results: {} }, {
        context: "lesson", confidence: !!(window.CL_PREFS && window.CL_PREFS.confidence),
      });
    });

    Alpine.data("cardBlock", function (id) {
      return { q: window.CL_LESSON.blocks[id], flipped: false };
    });

    Alpine.data("reflectBlock", function (id) {
      const b = window.CL_LESSON.blocks[id];
      return {
        b: b, text: b.saved || "", answer: b.answer_html, savedOnce: !!b.saved, busy: false,
        save: async function (ev) {
          const anchor = ev && ev.target;
          this.busy = true;
          const res = await CL.api("POST", "/api/reflect", { reflect_id: b.id, text: this.text });
          this.busy = false;
          if (!res) return;
          this.savedOnce = true;
          this.answer = res.answer_html || this.answer;
          CL.reward(res.reward, anchor);
        },
      };
    });

    /* ---------------------------------------------------------------- lesson page */
    Alpine.data("lessonPage", function (cfg) {
      return {
        cfg: cfg,
        phase: cfg.pretest.length && cfg.pretestEnabled && !cfg.pretestDone && !cfg.completed ? "pretest" : "lesson",
        pre: { answers: {}, results: null, correct: 0, total: 0, busy: false },
        post: { answers: {}, results: null, correct: 0, total: 0, busy: false },
        recall: { text: cfg.recall || "", submitted: !!cfg.recall, keyPoints: cfg.keyPoints || [], score: cfg.recallScore, busy: false },
        done: { completed: cfg.completed, result: null, busy: false },
        init: function () {
          const links = document.querySelectorAll(".toc a[data-toc]");
          if (!links.length || !("IntersectionObserver" in window)) return;
          const observer = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
              if (!entry.isIntersecting) return;
              links.forEach(function (a) { a.classList.toggle("active", a.dataset.toc === entry.target.id); });
            });
          }, { rootMargin: "-80px 0px -70% 0px" });
          document.querySelectorAll("#lesson-body h2[id]").forEach(function (h) { observer.observe(h); });
        },
        submitTest: async function (phase, ev) {
          const store = phase === "pretest" ? this.pre : this.post;
          const anchor = ev && ev.target;
          store.busy = true;
          const res = await CL.api("POST", "/api/lessons/test", { course: cfg.course, lesson: cfg.lesson, phase: phase, answers: store.answers });
          store.busy = false;
          if (!res) return;
          store.results = res.results;
          store.correct = res.correct;
          store.total = res.total;
          if (phase === "pretest") this.cfg.pretestScore = [res.correct, res.total];
          else if (res.pretest) this.cfg.pretestScore = res.pretest;
          CL.reward(res.reward, anchor);
        },
        startLesson: function () {
          this.phase = "lesson";
          this.$nextTick(function () { document.getElementById("lesson-body").scrollIntoView({ behavior: "smooth", block: "start" }); });
        },
        submitRecall: async function (ev) {
          const anchor = ev && ev.target;
          this.recall.busy = true;
          const res = await CL.api("POST", "/api/recall", { course: cfg.course, lesson: cfg.lesson, text: this.recall.text });
          this.recall.busy = false;
          if (!res) return;
          this.recall.keyPoints = res.key_points;
          this.recall.submitted = true;
          CL.reward(res.reward, anchor);
        },
        rateRecall: async function (score) {
          this.recall.score = score;
          await CL.api("POST", "/api/recall", { course: cfg.course, lesson: cfg.lesson, score: score });
        },
        complete: async function (ev) {
          const anchor = ev && ev.target;
          this.done.busy = true;
          const res = await CL.api("POST", "/api/lessons/complete", { course: cfg.course, lesson: cfg.lesson });
          this.done.busy = false;
          if (!res) return;
          this.done.completed = true;
          this.done.result = res;
          CL.reward(res.reward, anchor);
          if (res.course_done && res.newly) CL.confetti(220);
        },
      };
    });

    /* ---------------------------------------------------------------- review session */
    Alpine.data("reviewSession", function (cfg) {
      return {
        cfg: Object.assign({}, cfg), state: "loading", item: null, seq: 0, position: 0,
        store: { answers: {}, results: {} },
        done: 0, correct: 0, graded: 0, xp: 0, remaining: 0, answered: false,
        flipped: false, rated: false, typed: "", back: "", startedAt: 0,
        countdown: "", waitUntil: 0, timer: null, exclude: [],
        get progress() {
          const total = this.done + this.remaining;
          return this.cfg.mode === "practice" || !total ? 0 : Math.round((100 * this.done) / total);
        },
        start: function () { this.load(null); },
        load: async function (lastId) {
          const params = new URLSearchParams({ mode: this.cfg.mode, position: String(this.position) });
          if (this.cfg.course) params.set("course", this.cfg.course);
          if (this.cfg.module) params.set("module", this.cfg.module);
          if (lastId) params.set("last", lastId);
          if (this.cfg.mode === "practice") params.set("exclude", this.exclude.join(","));
          const res = await CL.api("GET", "/api/review/next?" + params.toString());
          if (!res) { this.state = "done"; return; }
          this.remaining = res.summary.total;
          if (res.item) this.show(res.item);
          else if (res.wait) this.startWait(res.wait);
          else { this.state = "done"; this.item = null; }
        },
        show: function (item) {
          this.item = item;
          this.store = { answers: {}, results: {} };
          this.answered = false; this.flipped = false; this.rated = false; this.typed = ""; this.back = "";
          this.startedAt = Date.now();
          this.seq += 1;
          this.state = "item";
        },
        onAnswered: function (detail) {
          if (!this.item || detail.item.id !== this.item.id) return;
          this.answered = true;
          this.done += 1; this.graded += 1;
          if (detail.result.correct) this.correct += 1;
          if (detail.result.reward) this.xp += detail.result.reward.xp;
        },
        flip: function () {
          if (this.flipped) return;
          this.back = this.item.back_html || "";
          this.flipped = true;
        },
        rate: async function (rating) {
          if (this.rated) return;
          this.rated = true;
          const anchor = document.activeElement;
          const res = await CL.api("POST", "/api/answer", {
            item_id: this.item.id, rating: rating, duration_ms: Math.min(Date.now() - this.startedAt, 3600000),
            context: this.cfg.mode === "practice" ? "practice" : "review",
          });
          if (!res) { this.rated = false; return; }
          this.done += 1;
          if (res.reward) { this.xp += res.reward.xp; CL.reward(res.reward, anchor); }
          this.next();
        },
        next: function () {
          const last = this.item ? this.item.id : null;
          if (this.cfg.mode === "practice" && last) this.exclude.push(last);
          this.position += 1;
          this.load(last);
        },
        startWait: function (seconds) {
          const self = this;
          this.state = "wait";
          this.waitUntil = Date.now() + seconds * 1000;
          clearInterval(this.timer);
          const tick = function () {
            const left = Math.max(0, Math.round((self.waitUntil - Date.now()) / 1000));
            self.countdown = Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
            if (left <= 0) { clearInterval(self.timer); self.load(null); }
          };
          tick();
          this.timer = setInterval(tick, 1000);
        },
        practiceNow: function () {
          clearInterval(this.timer);
          this.cfg.mode = "practice";
          this.exclude = [];
          this.position = 0;
          this.state = "loading";
          this.load(null);
        },
        finish: function () { clearInterval(this.timer); this.state = "done"; },
        suspend: async function () {
          if (!this.item || !confirm("Suspend this item? It will stop appearing in reviews.")) return;
          const res = await CL.api("POST", "/api/items/" + encodeURIComponent(this.item.id) + "/suspend", { suspended: true });
          if (res) { CL.toast({ title: "Item suspended" }); this.next(); }
        },
        onKey: function (e) {
          if (this.state !== "item" || !this.item || e.ctrlKey || e.metaKey || e.altKey) return;
          if (typing(e.target) && !(this.item.kind === "card" && e.key === "Enter")) return;
          if (e.target.closest && e.target.closest("button, a") && (e.key === "Enter" || e.key === " ")) return;
          if (this.answered) {
            if (e.key === "Enter" && !e.repeat) { e.preventDefault(); this.next(); }
            return;
          }
          if (this.item.kind !== "card") return;
          if (!this.flipped && (e.key === " " || e.key === "Enter")) { e.preventDefault(); this.flip(); }
          else if (this.flipped && !this.rated && /^[1-4]$/.test(e.key)) { e.preventDefault(); this.rate(Number(e.key)); }
        },
      };
    });

    /* ---------------------------------------------------------------- exam */
    Alpine.data("examSession", function (cfg) {
      return {
        cfg: cfg, index: 0, submitting: false, secondsLeft: 0, clock: "", interval: null, timers: {},
        questions: cfg.questions.map(function (q) { return Object.assign({}, q); }),
        store: { answers: {}, results: null },
        deadline: new Date(cfg.deadline).getTime(),
        init: function () {
          const self = this;
          this.questions.forEach(function (q) { self.store.answers[q.id] = (q.answer || []).slice(); });
          this.tick();
          this.interval = setInterval(function () { self.tick(); }, 1000);
        },
        get current() { return this.questions[this.index]; },
        get answeredCount() { const self = this; return this.questions.filter(function (q) { return self.isAnswered(q); }).length; },
        get flaggedCount() { return this.questions.filter(function (q) { return q.flagged; }).length; },
        isAnswered: function (q) { const a = this.store.answers[q.id]; return Array.isArray(a) && a.length > 0; },
        tick: function () {
          this.secondsLeft = Math.max(0, Math.round((this.deadline - Date.now()) / 1000));
          const h = Math.floor(this.secondsLeft / 3600), m = Math.floor((this.secondsLeft % 3600) / 60), s = this.secondsLeft % 60;
          this.clock = (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0");
          if (this.secondsLeft <= 0 && !this.submitting) {
            clearInterval(this.interval);
            CL.toast({ title: "Time is up", body: "Submitting your answers…" });
            this.submit();
          }
        },
        go: function (i) { if (i >= 0 && i < this.questions.length) this.index = i; },
        save: function (detail) {
          const self = this;
          clearTimeout(this.timers[detail.id]);
          this.timers[detail.id] = setTimeout(function () { delete self.timers[detail.id]; self.persist(detail.id); }, 250);
        },
        persist: function (id) {
          const q = this.questions.find(function (x) { return x.id === id; });
          return CL.api("POST", "/api/exams/" + cfg.id + "/answer", { item_id: id, answer: this.store.answers[id] || [], flagged: !!(q && q.flagged) }, { quiet: true });
        },
        toggleFlag: function () { this.current.flagged = !this.current.flagged; this.persist(this.current.id); },
        onKey: function (e) {
          if (typing(e.target)) return;
          if (e.key === "ArrowRight") this.go(this.index + 1);
          else if (e.key === "ArrowLeft") this.go(this.index - 1);
        },
        confirmSubmit: function () {
          const missing = this.questions.length - this.answeredCount;
          if (missing && !confirm(missing + " question" + (missing === 1 ? " is" : "s are") + " unanswered. Submit anyway?")) return;
          this.submit();
        },
        submit: async function () {
          if (this.submitting) return;
          this.submitting = true;
          const self = this;
          const pending = Object.keys(this.timers).map(function (id) { clearTimeout(self.timers[id]); delete self.timers[id]; return self.persist(id); });
          await Promise.all(pending);
          const res = await CL.api("POST", "/api/exams/" + cfg.id + "/submit");
          if (!res) { this.submitting = false; return; }
          CL.queueReward(res.reward);
          location.href = res.redirect;
        },
      };
    });
  });
})();
