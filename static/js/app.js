/* ==========================================================================
   Lexxora v3.0 — Production Frontend Controller (Zero-CDN, 100% Local API)
   Connects Dashboard, 6 Learning Studio Interfaces, Web Audio 16kHz PCM WAV
   Recorder, Offline Piper TTS Audio Player, & Distraction-Free CBT Exams
   directly to FastAPI + SQLite (data/lexxora.db).
   ========================================================================== */

(function () {
  "use strict";

  var state = {
    track: "en",
    view: "dashboard",
    learnTab: "srs",
    bootstrap: null,
    grammarIndex: 0,
    listeningIndex: 0,
    readingIndex: 0,
    audioSpeed: "1.0x",
    listeningPlaying: false,
    mic: {
      recording: false,
      audioCtx: null,
      mediaStream: null,
      processor: null,
      source: null,
      pcmChunks: [],
      sampleRate: 16000,
      seconds: 0,
      timerId: null
    },
    exam: {
      active: false,
      submitting: false,
      type: "toefl",
      qIndex: 0,
      secondsLeft: 900,
      totalSeconds: 900,
      timerId: null,
      audioPlayedMap: {},
      answers: {},
      bookmarks: {}
    }
  };

  var audioEl = document.getElementById("offlineAudioPlayer");
  var sheetDialog = document.getElementById("answerSheetDialog");

  // Modern Web Guidance: Mandatory fallback for browsers without <dialog closedby="any">
  if (sheetDialog && !("closedBy" in HTMLDialogElement.prototype)) {
    sheetDialog.addEventListener("click", function (event) {
      if (event.target !== sheetDialog) return;
      var rect = sheetDialog.getBoundingClientRect();
      var inside =
        rect.top <= event.clientY &&
        event.clientY <= rect.top + rect.height &&
        rect.left <= event.clientX &&
        event.clientX <= rect.left + rect.width;
      if (!inside) sheetDialog.close();
    });
  }

  // Modern Web Guidance: Keyboard Arrow Navigation + hidden="until-found" beforematch sync
  var learnTabs = ["srs", "grammar", "listening", "reading", "writing", "speaking"];
  var tablistEl = document.getElementById("learnSubTablist");
  if (tablistEl) {
    tablistEl.addEventListener("keydown", function (e) {
      var idx = learnTabs.indexOf(state.learnTab);
      if (e.key === "ArrowRight") {
        e.preventDefault();
        var nxt = learnTabs[(idx + 1) % learnTabs.length];
        selectLearnTab(nxt);
        document.getElementById("subtab-" + nxt).focus();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        var prv = learnTabs[(idx - 1 + learnTabs.length) % learnTabs.length];
        selectLearnTab(prv);
        document.getElementById("subtab-" + prv).focus();
      }
    });
  }

  learnTabs.forEach(function (tabId) {
    var panel = document.getElementById("learn-panel-" + tabId);
    if (panel) {
      panel.addEventListener("beforematch", function () {
        selectLearnTab(tabId);
      });
    }
  });

  // Audio player progress bindings for Listening module
  audioEl.addEventListener("timeupdate", function () {
    if (!state.listeningPlaying) return;
    var dur = audioEl.duration || 24;
    var cur = audioEl.currentTime || 0;
    var pct = Math.min(100, Math.round((cur / dur) * 100));
    document.getElementById("listenProgressFill").style.width = pct + "%";
    document.getElementById("listenTimeCurrent").textContent = formatSeconds(Math.floor(cur));
    if (isFinite(audioEl.duration) && audioEl.duration > 0) {
      document.getElementById("listenTimeTotal").textContent = formatSeconds(Math.ceil(audioEl.duration));
    }
  });

  audioEl.addEventListener("ended", function () {
    if (state.listeningPlaying) {
      state.listeningPlaying = false;
      setListeningIcon(false);
      document.getElementById("listenProgressFill").style.width = "100%";
    }
  });

  function formatSeconds(sec) {
    var m = Math.floor(sec / 60);
    var s = sec % 60;
    return (m < 10 ? "0" + m : "" + m) + ":" + (s < 10 ? "0" + s : "" + s);
  }

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function notify(msg) {
    var box = document.getElementById("statusToast");
    document.getElementById("statusToastText").textContent = msg;
    box.classList.remove("hidden");
    clearTimeout(window._lexToastTimer);
    window._lexToastTimer = setTimeout(function () {
      box.classList.add("hidden");
    }, 3600);
  }

  async function apiJson(url, options) {
    var opts = options || {};
    opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    var resp = await fetch(url, opts);
    if (!resp.ok) {
      var errTxt = await resp.text();
      throw new Error(errTxt || "HTTP " + resp.status);
    }
    return await resp.json();
  }

  // =========================================================================
  // INITIALIZATION & RUNTIME HEALTH TELEMETRY
  // =========================================================================
  async function loadBootstrap(trackOverride) {
    try {
      var qs = trackOverride ? "?track=" + encodeURIComponent(trackOverride) : "";
      var data = await apiJson("/api/bootstrap" + qs, { method: "GET" });
      applyBootstrapState(data, true);
    } catch (err) {
      notify("Gagal memuat data server lokal: " + err.message);
    }
  }

  function applyBootstrapState(data, rerenderStudio) {
    state.bootstrap = data;
    state.track = data.track;
    syncTrackButtons();
    if (data.runtime) {
      renderHardwareFooter(data.runtime);
    }
    renderDashboard();
    renderExamLobbyHistory();
    if (rerenderStudio) {
      state.grammarIndex = 0;
      state.listeningIndex = 0;
      state.readingIndex = 0;
      renderLearningStudio();
    } else {
      renderSrsCard();
    }
  }

  function renderHardwareFooter(rt) {
    var llm = rt.llm_gpu || {};
    var aud = rt.audio_cpu || {};

    var modelLbl = llm.gguf_ready ? llm.model_name.replace(".gguf", "") : "Rubric Engine (CPU Ready)";
    document.getElementById("hwModelLabel").textContent = modelLbl;

    var used = llm.vram_used_gb || 0;
    var tot = llm.vram_total_gb || 6.0;
    document.getElementById("hwVramLabel").textContent = used.toFixed(1) + " / " + tot.toFixed(1) + " GB";
    var pct = llm.gguf_ready ? Math.min(96, Math.max(12, Math.round((used / tot) * 100))) : 18;
    document.getElementById("hwVramBar").style.width = pct + "%";

    var audParts = [];
    audParts.push(aud.whisper_ready ? "Whisper int8" : "Whisper setup");
    audParts.push(aud.piper_ready ? "Piper ONNX" : "Audio Fallback");
    document.getElementById("hwAudioLabel").textContent = "CPU: " + audParts.join(" + ");
  }

  function syncTrackButtons() {
    var isEn = state.track === "en";
    document.getElementById("sideLangEn").classList.toggle("is-active", isEn);
    document.getElementById("sideLangZh").classList.toggle("is-active", !isEn);
    document.getElementById("mobLangEn").classList.toggle("is-active", isEn);
    document.getElementById("mobLangZh").classList.toggle("is-active", !isEn);
  }

  // =========================================================================
  // NAVIGATION & TRACK SWITCHING
  // =========================================================================
  window.switchTrack = async function (track) {
    if (state.exam.active) return;
    stopAudioPlayback();
    try {
      var data = await apiJson("/api/track", {
        method: "POST",
        body: JSON.stringify({ track: track })
      });
      applyBootstrapState(data, true);
      notify(
        track === "en"
          ? "Jalur belajar aktif: English (CEFR / ETS TOEFL iBT 2026 / IELTS)."
          : "Jalur belajar aktif: Mandarin (CLEC HSK 3.0 Resmi Level 1-9)."
      );
    } catch (err) {
      notify("Gagal mengganti jalur bahasa: " + err.message);
    }
  };

  window.navigateView = function (view) {
    state.view = view;
    var views = ["dashboard", "learn", "exam"];
    var titles = {
      dashboard: "Dashboard | Lexxora Offline EdTech",
      learn: "Learning Studio | Lexxora Offline EdTech",
      exam: "Official CBT Mock Exams | Lexxora Offline EdTech"
    };
    document.title = titles[view] || "Lexxora";

    views.forEach(function (v) {
      document.getElementById("view-" + v).classList.toggle("hidden", v !== view);
      var deskBtn = document.getElementById("nav-" + v);
      if (deskBtn) {
        if (v === view) deskBtn.setAttribute("aria-current", "page");
        else deskBtn.removeAttribute("aria-current");
      }
      var mobBtn = document.getElementById("mob-nav-" + v);
      if (mobBtn) {
        if (v === view) mobBtn.setAttribute("aria-current", "page");
        else mobBtn.removeAttribute("aria-current");
      }
    });
    document.getElementById("nav-srs").removeAttribute("aria-current");
    document.getElementById("mob-nav-srs").removeAttribute("aria-current");
    updateChromeVisibility();
  };

  window.openLearnSubtab = function (tab) {
    navigateView("learn");
    selectLearnTab(tab);
    if (tab === "srs") {
      document.getElementById("nav-learn").removeAttribute("aria-current");
      document.getElementById("nav-srs").setAttribute("aria-current", "page");
      document.getElementById("mob-nav-learn").removeAttribute("aria-current");
      document.getElementById("mob-nav-srs").setAttribute("aria-current", "page");
    }
  };

  window.resumePrimaryLesson = function () {
    var target =
      (state.bootstrap &&
        state.bootstrap.dashboard &&
        state.bootstrap.dashboard.continueUnit &&
        state.bootstrap.dashboard.continueUnit.targetTab) ||
      "grammar";
    openLearnSubtab(target);
  };

  function updateChromeVisibility() {
    var hideNav = state.view === "exam" && state.exam.active;
    var side = document.getElementById("desktopSidebar");
    side.classList.toggle("exam-hidden", hideNav);
    document.getElementById("mobileTopBar").classList.toggle("hidden", hideNav);
    document.getElementById("mobileBottomNav").classList.toggle("hidden", hideNav);
  }

  // =========================================================================
  // VIEW 1: DASHBOARD RENDERING
  // =========================================================================
  function renderDashboard() {
    if (!state.bootstrap) return;
    var prof = state.bootstrap.profile;
    var dash = state.bootstrap.dashboard;
    var studio = state.bootstrap.studio;

    document.getElementById("dashTrackKicker").textContent = dash.kicker;
    document.getElementById("dashWelcomeTitle").textContent = dash.welcomeTitle;
    document.getElementById("dashWelcomeSub").textContent = dash.welcomeSub;
    document.getElementById("overallProficiencyTag").textContent = dash.overallTag;
    document.getElementById("canDoCaption").textContent = "Standar Kompetensi: " + dash.canDoSummary;

    document.getElementById("streakValue").textContent = prof.streak_days + " Hari Beruntun";
    var goalTarget = prof.daily_goal_minutes || 30;
    var minsDone = prof.minutes_done_today || 0;
    document.getElementById("dailyGoalNumbers").textContent = minsDone + " / " + goalTarget + " mnt";
    document.getElementById("dailyGoalBar").style.width =
      Math.min(100, Math.round((minsDone / goalTarget) * 100)) + "%";

    document.getElementById("sidebarSrsBadge").textContent = String((studio.srsCards || []).length);

    // Continue Learning Module
    var cu = dash.continueUnit;
    document.getElementById("continueUnitCode").textContent = cu.unitCode;
    document.getElementById("continueModuleType").textContent = cu.moduleType;
    document.getElementById("continueTitle").textContent = cu.title;
    document.getElementById("continueDesc").textContent = cu.description;
    document.getElementById("continueBar").style.width = cu.progressPct + "%";
    document.getElementById("continuePct").textContent = cu.progressPct + "% selesai";

    // Recommended Exercises Rows
    var recBox = document.getElementById("recommendedList");
    recBox.innerHTML = "";
    (dash.recommended || []).forEach(function (item) {
      var row = document.createElement("div");
      row.className = "action-row";
      row.innerHTML =
        '<div class="stack-2 min-w-0">' +
          '<div class="text-sm font-medium text-primary hanzi-text">' + escapeHtml(item.title) + "</div>" +
          '<div class="flex items-center gap-2 text-xs text-muted">' +
            '<span class="text-warn font-medium">' + escapeHtml(item.tag) + "</span>" +
            '<span aria-hidden="true">•</span>' +
            '<span class="tabular">' + escapeHtml(item.duration) + "</span>" +
          "</div>" +
        "</div>" +
        '<button type="button" class="btn-secondary shrink-0">Mulai Latihan</button>';
      row.querySelector("button").onclick = function () {
        openLearnSubtab(item.targetTab);
      };
      recBox.appendChild(row);
    });

    // Weekly SVG Bar Chart
    var wk = dash.weeklyAnalytics;
    document.getElementById("weeklyTotalMin").textContent = wk.totalMinutes + " mnt";
    document.getElementById("weeklyAccuracy").textContent = wk.averageAccuracy + "%";

    var svg = document.getElementById("weeklyChartSvg");
    var pts = wk.days || [];
    var maxVal = 40;
    pts.forEach(function (p) {
      if (p.minutes > maxVal) maxVal = p.minutes + 5;
    });

    var svgHtml = "";
    svgHtml += '<title>Grafik menit belajar harian selama 7 hari terakhir</title>';
    svgHtml += '<line x1="34" y1="20" x2="544" y2="20" stroke="#f3f4f6" stroke-width="1"/>';
    svgHtml += '<line x1="34" y1="67" x2="544" y2="67" stroke="#f3f4f6" stroke-width="1"/>';
    svgHtml += '<line x1="34" y1="115" x2="544" y2="115" stroke="#e5e7eb" stroke-width="1"/>';
    svgHtml += '<text x="2" y="24" fill="#6b7280" font-size="11">' + maxVal + "m</text>";
    svgHtml += '<text x="2" y="71" fill="#6b7280" font-size="11">' + Math.round(maxVal / 2) + "m</text>";

    pts.forEach(function (pt, b) {
      var barH = Math.max(5, Math.round((pt.minutes / maxVal) * 92));
      var x = 60 + b * 68;
      var y = 115 - barH;
      var fill = pt.is_today ? "#15803d" : "#1e3a5f";
      svgHtml += '<rect x="' + x + '" y="' + y + '" width="32" height="' + barH + '" rx="4" fill="' + fill + '"/>';
      svgHtml +=
        '<text x="' + (x + 16) + '" y="' + (y - 6) + '" text-anchor="middle" fill="#374151" font-size="11">' +
        pt.minutes +
        "</text>";
      svgHtml +=
        '<text x="' + (x + 16) + '" y="136" text-anchor="middle" fill="#6b7280" font-size="11">' +
        escapeHtml(pt.day) +
        "</text>";
    });
    svg.innerHTML = svgHtml;

    // Daily Goals Checklist
    var goalsCfg = [
      { key: "srs", label: "Selesaikan seluruh kartu kosakata SRS jatuh tempo" },
      { key: "grammar", label: "Pelajari 1 konsep tata bahasa & jawab benar cek pemahaman" },
      { key: "output", label: "Kirim 1 latihan Writing atau Speaking terstruktur" }
    ];
    var doneCount = 0;
    var gList = document.getElementById("dailyGoalsList");
    gList.innerHTML = "";
    goalsCfg.forEach(function (g) {
      var isDone = !!(prof.goals_done && prof.goals_done[g.key]);
      if (isDone) doneCount++;
      var li = document.createElement("li");
      li.className = "flex items-start gap-2";
      var boxStyle = isDone
        ? "background-color: var(--status-success); border-color: var(--status-success); color: #ffffff;"
        : "background-color: #ffffff; border-color: var(--border-strong);";
      li.innerHTML =
        '<span class="inline-flex items-center justify-center shrink-0" style="margin-top: 2px; width: 16px; height: 16px; border-radius: 4px; border: 1px solid; ' +
        boxStyle +
        '" aria-hidden="true">' +
        (isDone
          ? '<svg style="width:11px;height:11px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg>'
          : "") +
        "</span>" +
        '<span class="' + (isDone ? "text-muted line-through" : "text-primary") + '">' +
        escapeHtml(g.label) +
        "</span>";
      gList.appendChild(li);
    });
    document.getElementById("goalChecklistCount").textContent = doneCount + " / 3 selesai";

    // Skill Proficiency Breakdown
    var skBox = document.getElementById("skillBreakdownList");
    skBox.innerHTML = "";
    (dash.skills || []).forEach(function (sk) {
      var div = document.createElement("div");
      div.className = "stack-2";
      div.innerHTML =
        '<div class="flex items-center justify-between text-xs gap-2">' +
          '<span class="font-medium text-primary truncate">' + escapeHtml(sk.name) + "</span>" +
          '<span class="text-muted tabular shrink-0">' + escapeHtml(sk.level) + " (Elo " + Math.round(sk.elo) + ")</span>" +
        "</div>" +
        '<div class="progress-track">' +
          '<div class="progress-fill" style="width:' + sk.pct + '%;"></div>' +
        "</div>";
      skBox.appendChild(div);
    });

    // Upcoming Mock Exams
    var exBox = document.getElementById("upcomingExamsList");
    exBox.innerHTML = "";
    (dash.upcomingExams || []).forEach(function (ex) {
      var card = document.createElement("div");
      card.className = "card-subtle p-3 flex items-center justify-between gap-2";
      card.innerHTML =
        '<div class="min-w-0">' +
          '<div class="text-xs font-semibold text-primary truncate">' + escapeHtml(ex.name) + "</div>" +
          '<div class="text-xs text-muted tabular">' + escapeHtml(ex.meta) + "</div>" +
        "</div>" +
        '<button type="button" class="btn-secondary shrink-0">Uji CBT</button>';
      card.querySelector("button").onclick = function () {
        navigateView("exam");
        launchActiveExam(ex.id);
      };
      exBox.appendChild(card);
    });
  }

  // =========================================================================
  // VIEW 2: LEARNING STUDIO
  // =========================================================================
  window.selectLearnTab = function (tab) {
    state.learnTab = tab;
    stopAudioPlayback();
    learnTabs.forEach(function (t) {
      var btn = document.getElementById("subtab-" + t);
      var panel = document.getElementById("learn-panel-" + t);
      var sel = t === tab;
      btn.setAttribute("aria-selected", sel ? "true" : "false");
      btn.setAttribute("tabindex", sel ? "0" : "-1");
      if (sel) {
        panel.removeAttribute("hidden");
        btn.scrollIntoView({ block: "nearest", inline: "nearest" });
      } else {
        panel.setAttribute("hidden", "until-found");
      }
    });
  };

  function renderLearningStudio() {
    if (!state.bootstrap) return;
    var dash = state.bootstrap.dashboard;
    var studio = state.bootstrap.studio;
    document.getElementById("learnHeaderKicker").textContent = dash.kicker;

    renderSrsCard();
    populateGrammarSelector();
    renderGrammarLesson();
    populateListeningSelector();
    renderListeningExercise();
    renderReadingExercise();
    renderWritingStudio();
    renderSpeakingStudio();
  }

  // 2.1 SRS Flashcards (FSRS-lite backed by SQLite)
  function renderSrsCard() {
    if (!state.bootstrap) return;
    var studio = state.bootstrap.studio;
    var cards = studio.srsCards || [];
    document.getElementById("sidebarSrsBadge").textContent = String(cards.length);

    if (cards.length === 0) {
      document.getElementById("srsActiveContainer").classList.add("hidden");
      document.getElementById("srsEmptyState").classList.remove("hidden");
      return;
    }

    document.getElementById("srsActiveContainer").classList.remove("hidden");
    document.getElementById("srsEmptyState").classList.add("hidden");

    var c = cards[0];
    document.getElementById("srsDeckLabel").textContent = studio.srsDeckName;
    document.getElementById("srsQueueCounter").textContent = "Tersisa " + cards.length + " kartu jatuh tempo";
    document.getElementById("srsLevelTag").textContent = c.level;
    document.getElementById("srsFrontWord").textContent = c.word;
    document.getElementById("srsFrontWord").setAttribute("lang", state.track === "zh" ? "zh-Hans" : "en");
    document.getElementById("srsPronunciation").textContent = c.pron;
    document.getElementById("srsExampleSentence").textContent = c.example;
    document.getElementById("srsMeaningId").textContent = c.meaning;
    document.getElementById("srsLaymanNote").textContent = c.note;

    var iv = c.intervals || { again: "< 10 menit", hard: "1 hari", good: "3 hari", easy: "7 hari" };
    document.getElementById("intAgain").textContent = iv.again;
    document.getElementById("intHard").textContent = iv.hard;
    document.getElementById("intGood").textContent = iv.good;
    document.getElementById("intEasy").textContent = iv.easy;

    document.getElementById("srsBackArea").classList.add("hidden");
    document.getElementById("srsRevealBtnWrap").classList.remove("hidden");
    document.getElementById("srsRateBtnsWrap").classList.add("hidden");
  }

  window.revealSrsCard = function () {
    document.getElementById("srsBackArea").classList.remove("hidden");
    document.getElementById("srsRevealBtnWrap").classList.add("hidden");
    document.getElementById("srsRateBtnsWrap").classList.remove("hidden");
  };

  window.rateSrsCard = async function (rating) {
    var cards = (state.bootstrap && state.bootstrap.studio && state.bootstrap.studio.srsCards) || [];
    if (!cards.length) return;
    var card = cards[0];
    try {
      var res = await apiJson("/api/srs/review", {
        method: "POST",
        body: JSON.stringify({ card_id: card.card_id, rating: rating })
      });
      applyBootstrapState(res.bootstrap, false);
      notify(
        "FSRS-lite disimpan ke lexxora.db (" +
          rating +
          " -> stabilitas S=" +
          res.review.new_stability +
          ")."
      );
    } catch (err) {
      notify("Gagal menyimpan jadwal SRS: " + err.message);
    }
  };

  window.loadExtraSrsBatch = async function () {
    try {
      var res = await apiJson("/api/srs/extra-batch", {
        method: "POST",
        body: JSON.stringify({ track: state.track, limit: 3 })
      });
      applyBootstrapState(res.bootstrap, false);
      notify("Dimuat " + res.unlocked_count + " kartu kosakata tambahan dari bank kurikulum.");
    } catch (err) {
      notify("Gagal memuat kartu tambahan: " + err.message);
    }
  };

  window.playSrsAudio = function () {
    var cards = (state.bootstrap && state.bootstrap.studio && state.bootstrap.studio.srsCards) || [];
    if (!cards.length) return;
    playOfflineTts(state.track, cards[0].tts_text || cards[0].word, "1.0x");
  };

  // 2.2 Grammar Lesson
  function populateGrammarSelector() {
    var lessons = (state.bootstrap.studio && state.bootstrap.studio.grammarLessons) || [];
    var sel = document.getElementById("grammarLessonSelect");
    sel.innerHTML = "";
    lessons.forEach(function (ls, idx) {
      var opt = document.createElement("option");
      opt.value = String(idx);
      opt.textContent = (ls.is_prefetched_ai ? "[Adaptif AI] " : "") + ls.title;
      sel.appendChild(opt);
    });
    sel.value = String(state.grammarIndex);
  }

  window.changeGrammarLesson = function (val) {
    state.grammarIndex = parseInt(val, 10) || 0;
    renderGrammarLesson();
  };

  function renderGrammarLesson() {
    var lessons = (state.bootstrap.studio && state.bootstrap.studio.grammarLessons) || [];
    if (!lessons.length) return;
    var ls = lessons[Math.min(state.grammarIndex, lessons.length - 1)];

    var gArt = document.getElementById("grammarArticleBox");
    gArt.innerHTML =
      '<div class="flex items-center justify-between gap-2">' +
        '<span class="kicker">Zero-Jargon Grammar Guide</span>' +
        '<span class="badge">' + escapeHtml(ls.cefr || "Adaptive") + "</span>" +
      "</div>" +
      '<h2 class="text-lg font-semibold text-primary hanzi-text">' + escapeHtml(ls.title) + "</h2>" +
      '<p class="text-sm text-secondary leading-relaxed hanzi-text">' + escapeHtml(ls.intro) + "</p>" +
      '<div class="card-subtle p-4 stack-2 text-xs">' +
        '<div class="font-semibold text-primary">' + escapeHtml(ls.rule_title) + "</div>" +
        '<p class="text-secondary leading-relaxed hanzi-text">' + escapeHtml(ls.rule_body) + "</p>" +
        '<div class="stack-2 font-mono hanzi-text" style="padding-top: 6px;">' +
          '<div class="text-error">Kurang tepat : ' + escapeHtml(ls.wrong_example) + "</div>" +
          '<div class="text-success font-semibold">Sudah tepat  : ' + escapeHtml(ls.right_example) + "</div>" +
        "</div>" +
      "</div>";

    var gChk = document.getElementById("grammarCheckBox");
    gChk.innerHTML =
      '<div class="kicker">Cek Pemahaman Cepat</div>' +
      '<p class="text-sm font-medium text-primary hanzi-text">' + escapeHtml(ls.check_prompt) + "</p>" +
      '<div id="grammarOptionsWrap" class="stack-2"></div>' +
      '<div id="grammarFeedbackMsg" class="hidden feedback-box hanzi-text"></div>';

    var wrap = gChk.querySelector("#grammarOptionsWrap");
    (ls.options || []).forEach(function (opt) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "choice-btn hanzi-text";
      btn.textContent = opt.text;
      btn.onclick = async function () {
        wrap.querySelectorAll(".choice-btn").forEach(function (el) {
          el.classList.remove("is-selected");
        });
        btn.classList.add("is-selected");

        var fb = document.getElementById("grammarFeedbackMsg");
        fb.className = "feedback-box hanzi-text " + (opt.ok ? "feedback-success" : "feedback-warn");
        fb.textContent = opt.why;
        fb.classList.remove("hidden");

        try {
          var res = await apiJson("/api/practice/check", {
            method: "POST",
            body: JSON.stringify({
              track: state.track,
              skill: "grammar",
              item_id: ls.lesson_id || "gram_01",
              is_correct: !!opt.ok,
              error_tag: ls.error_tag || "",
              item_elo: ls.elo_difficulty || 1320
            })
          });
          var deltaSign = res.elo_delta >= 0 ? "+" : "";
          applyBootstrapState(res.bootstrap, false);
          notify("Rating Elo diperbarui (" + deltaSign + res.elo_delta + " -> " + Math.round(res.new_elo) + ").");
        } catch (err) {
          /* silent fallback */
        }
      };
      wrap.appendChild(btn);
    });
  }

  // 2.3 Listening Exercise (Offline Piper TTS Streaming)
  function populateListeningSelector() {
    var list = (state.bootstrap.studio && state.bootstrap.studio.listeningExercises) || [];
    var sel = document.getElementById("listeningSelect");
    sel.innerHTML = "";
    list.forEach(function (ex, idx) {
      var opt = document.createElement("option");
      opt.value = String(idx);
      opt.textContent = ex.title;
      sel.appendChild(opt);
    });
    sel.value = String(state.listeningIndex);
  }

  window.changeListeningExercise = function (val) {
    stopAudioPlayback();
    state.listeningIndex = parseInt(val, 10) || 0;
    renderListeningExercise();
  };

  function renderListeningExercise() {
    var list = (state.bootstrap.studio && state.bootstrap.studio.listeningExercises) || [];
    if (!list.length) return;
    var ex = list[Math.min(state.listeningIndex, list.length - 1)];

    document.getElementById("listenBadge").textContent = ex.badge;
    document.getElementById("listenTitle").textContent = ex.title;
    document.getElementById("listenProgressFill").style.width = "0%";
    document.getElementById("listenTimeCurrent").textContent = "00:00";
    document.getElementById("listenTimeTotal").textContent = formatSeconds(ex.duration_sec || 24);
    document.getElementById("listenTranscriptBox").innerHTML = ex.transcript_html;
    document.getElementById("listenTranscriptBox").classList.add("hidden");

    var lQ = document.getElementById("listenQuestionArea");
    lQ.innerHTML =
      '<p class="text-sm font-medium text-primary">' + escapeHtml(ex.question) + "</p>" +
      '<div id="listenOpts" class="stack-2"></div>' +
      '<div id="listenFb" class="hidden feedback-box"></div>';

    var lOpts = lQ.querySelector("#listenOpts");
    (ex.options || []).forEach(function (opt) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "choice-btn hanzi-text";
      btn.textContent = opt.text;
      btn.onclick = async function () {
        lOpts.querySelectorAll(".choice-btn").forEach(function (el) {
          el.classList.remove("is-selected");
        });
        btn.classList.add("is-selected");

        var fb = document.getElementById("listenFb");
        fb.className = "feedback-box " + (opt.ok ? "feedback-success" : "feedback-warn");
        fb.textContent = opt.ok
          ? "Benar. Kamu menangkap alasan kunci di dalam rekaman dialog dengan tepat."
          : "Kurang tepat. Coba putar ulang dengan kecepatan 0.85x Pemula atau buka transkrip di bawah.";
        fb.classList.remove("hidden");

        try {
          var res = await apiJson("/api/practice/check", {
            method: "POST",
            body: JSON.stringify({
              track: state.track,
              skill: "listening",
              item_id: ex.exercise_id,
              is_correct: !!opt.ok,
              error_tag: ex.error_tag || "",
              item_elo: ex.elo_difficulty || 1340
            })
          });
          applyBootstrapState(res.bootstrap, false);
        } catch (err) {
          /* ignore */
        }
      };
      lOpts.appendChild(btn);
    });
  }

  function setListeningIcon(isPlaying) {
    var icon = document.getElementById("listenPlayIcon");
    if (!icon) return;
    icon.innerHTML = isPlaying
      ? '<rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/>'
      : '<polygon points="6 4 20 12 6 20 6 4"/>';
  }

  function stopAudioPlayback() {
    try {
      audioEl.pause();
      audioEl.currentTime = 0;
    } catch (e) {}
    state.listeningPlaying = false;
    setListeningIcon(false);
  }

  async function playOfflineTts(track, text, speed, onStarted) {
    var url =
      "/api/audio/tts?track=" +
      encodeURIComponent(track) +
      "&speed=" +
      encodeURIComponent(speed || "1.0x") +
      "&text=" +
      encodeURIComponent(text);
    try {
      audioEl.src = url;
      await audioEl.play();
      if (onStarted) onStarted();
      notify("Memutar audio Offline CPU TTS (" + (speed || "1.0x") + ") — 0 MB beban VRAM.");
    } catch (err) {
      notify("Pemutar audio browser memerlukan interaksi klik langsung.");
    }
  }

  window.setAudioSpeed = function (spd) {
    state.audioSpeed = spd;
    var slowBtn = document.getElementById("speedSlowBtn");
    var normBtn = document.getElementById("speedNormBtn");
    var activeStyle = "border-color: var(--accent-navy); background-color: var(--accent-navy-tint); color: var(--accent-navy);";
    slowBtn.setAttribute("style", spd === "0.85x" ? activeStyle : "");
    normBtn.setAttribute("style", spd === "1.0x" ? activeStyle : "");
    if (state.listeningPlaying) {
      stopAudioPlayback();
    }
    notify("Kecepatan sintesis audio diatur ke " + spd + ".");
  };

  window.toggleListeningAudio = function () {
    var list = (state.bootstrap.studio && state.bootstrap.studio.listeningExercises) || [];
    if (!list.length) return;
    var ex = list[Math.min(state.listeningIndex, list.length - 1)];

    if (state.listeningPlaying) {
      audioEl.pause();
      state.listeningPlaying = false;
      setListeningIcon(false);
      return;
    }

    state.listeningPlaying = true;
    setListeningIcon(true);
    playOfflineTts(state.track, ex.audio_script, state.audioSpeed);
  };

  window.toggleListeningTranscript = function () {
    document.getElementById("listenTranscriptBox").classList.toggle("hidden");
  };

  // 2.4 Reading Comprehension (Split-Pane)
  function renderReadingExercise() {
    var list = (state.bootstrap.studio && state.bootstrap.studio.readingExercises) || [];
    if (!list.length) return;
    var ex = list[Math.min(state.readingIndex, list.length - 1)];

    document.getElementById("readingMeta").textContent = ex.meta;
    document.getElementById("readingTitle").textContent = ex.title;
    var rBody = document.getElementById("readingBody");
    rBody.setAttribute("lang", state.track === "zh" ? "zh-Hans" : "en");
    rBody.innerHTML = "";
    (ex.paragraphs || []).forEach(function (pTxt) {
      var p = document.createElement("p");
      p.textContent = pTxt;
      rBody.appendChild(p);
    });
    document.getElementById("readingGlossBox").innerHTML = ex.gloss_html;
    document.getElementById("readingGlossBox").classList.add("hidden");

    var rQuiz = document.getElementById("readingQuizBox");
    rQuiz.innerHTML =
      '<div class="kicker">Comprehension Check</div>' +
      '<p class="text-sm font-medium text-primary hanzi-text">' + escapeHtml(ex.question) + "</p>" +
      '<div id="readingOpts" class="stack-2"></div>' +
      '<div id="readingFb" class="hidden feedback-box hanzi-text"></div>';

    var rOpts = rQuiz.querySelector("#readingOpts");
    (ex.options || []).forEach(function (opt) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "choice-btn hanzi-text";
      btn.textContent = opt.text;
      btn.onclick = async function () {
        rOpts.querySelectorAll(".choice-btn").forEach(function (el) {
          el.classList.remove("is-selected");
        });
        btn.classList.add("is-selected");

        var fb = document.getElementById("readingFb");
        fb.className = "feedback-box hanzi-text " + (opt.ok ? "feedback-success" : "feedback-warn");
        fb.textContent = (opt.ok ? "Tepat! " : "Periksa kembali kalimat bukti di teks. ") + ex.explanation;
        fb.classList.remove("hidden");

        try {
          var res = await apiJson("/api/practice/check", {
            method: "POST",
            body: JSON.stringify({
              track: state.track,
              skill: "reading",
              item_id: ex.exercise_id,
              is_correct: !!opt.ok,
              error_tag: ex.error_tag || "",
              item_elo: ex.elo_difficulty || 1420
            })
          });
          applyBootstrapState(res.bootstrap, false);
        } catch (err) {
          /* ignore */
        }
      };
      rOpts.appendChild(btn);
    });
  }

  window.toggleReadingGloss = function () {
    document.getElementById("readingGlossBox").classList.toggle("hidden");
  };

  window.playReadingExcerptAudio = function () {
    var list = (state.bootstrap.studio && state.bootstrap.studio.readingExercises) || [];
    if (!list.length) return;
    var ex = list[Math.min(state.readingIndex, list.length - 1)];
    var cleanPara = (ex.paragraphs[0] || "").replace(/^\[\d+\]\s*/, "");
    playOfflineTts(state.track, cleanPara, state.audioSpeed);
  };

  // 2.5 Writing Practice & Official Rubric Grader
  function renderWritingStudio() {
    var prompts = (state.bootstrap.studio && state.bootstrap.studio.writingPrompts) || [];
    if (!prompts.length) return;
    var wp = prompts[0];
    document.getElementById("writingTaskBadge").textContent = wp.badge;
    document.getElementById("writingPromptText").textContent = wp.prompt;
    document.getElementById("writingInput").value = "";
    document.getElementById("writingCountNum").textContent = "0";
    document.getElementById("writingUnitLbl").textContent = state.track === "en" ? "kata" : "karakter";
    document.getElementById("writingIdleState").classList.remove("hidden");
    document.getElementById("writingLoadingState").classList.add("hidden");
    document.getElementById("writingResultState").classList.add("hidden");
  }

  window.updateWritingCount = function () {
    var val = document.getElementById("writingInput").value.trim();
    if (!val) {
      document.getElementById("writingCountNum").textContent = "0";
      return;
    }
    var n = state.track === "en" ? val.split(/\s+/).length : val.replace(/\s+/g, "").length;
    document.getElementById("writingCountNum").textContent = String(n);
  };

  window.loadSampleWriting = function () {
    var prompts = (state.bootstrap.studio && state.bootstrap.studio.writingPrompts) || [];
    if (!prompts.length) return;
    document.getElementById("writingInput").value = prompts[0].sample_input;
    updateWritingCount();
  };

  window.evaluateWritingPractice = async function () {
    var area = document.getElementById("writingInput");
    if (!area.value.trim()) {
      loadSampleWriting();
    }
    var promptText = document.getElementById("writingPromptText").textContent;

    document.getElementById("writingIdleState").classList.add("hidden");
    document.getElementById("writingResultState").classList.add("hidden");
    document.getElementById("writingLoadingState").classList.remove("hidden");
    document.getElementById("btnEvalWriting").disabled = true;

    try {
      var res = await apiJson("/api/writing/evaluate", {
        method: "POST",
        body: JSON.stringify({
          track: state.track,
          prompt_text: promptText,
          user_text: area.value.trim()
        })
      });
      var ev = res.evaluation;
      var html = "";

      // Headline Score Banner
      html +=
        '<div class="card-subtle p-3 flex items-center justify-between gap-2">' +
          '<span class="font-medium text-secondary">Estimasi Rubrik Resmi</span>' +
          '<span class="font-semibold text-primary tabular">' + escapeHtml(ev.estimated_score_headline) + "</span>" +
        "</div>";

      // Code-Switching Rescue Pill Section
      if (ev.code_switching_rescues && ev.code_switching_rescues.length > 0) {
        html += '<div class="feedback-box feedback-warn stack-2">';
        html += '<div class="font-semibold">Code-Switching Rescue (Jembatan Kata Indonesia):</div>';
        ev.code_switching_rescues.forEach(function (r) {
          html +=
            '<div class="hanzi-text"><code>' +
            escapeHtml(r.original_id) +
            "</code> -&gt; <strong>" +
            escapeHtml(r.target_upgrade) +
            "</strong></div>";
        });
        html += "</div>";
      }

      // 4-Criteria Official Rubric Table
      if (ev.criteria_scores && ev.criteria_scores.length > 0) {
        html += '<table class="editorial-table"><thead><tr><th scope="col">Kriteria Rubrik</th><th scope="col">Skor</th><th scope="col">Catatan</th></tr></thead><tbody>';
        ev.criteria_scores.forEach(function (c) {
          html +=
            "<tr>" +
              '<td class="font-medium text-primary">' + escapeHtml(c.name) + "</td>" +
              '<td class="tabular font-semibold text-navy">' + escapeHtml(c.score) + "</td>" +
              '<td class="text-secondary">' + escapeHtml(c.note) + "</td>" +
            "</tr>";
        });
        html += "</tbody></table>";
      }

      // Layman Fixes
      html += '<div class="stack-2"><div class="font-semibold text-primary">Perbaikan Utama (Bahasa Sederhana):</div>';
      (ev.layman_fixes || []).forEach(function (fx, idx) {
        html +=
          '<div class="card p-3 stack-2 hanzi-text">' +
            '<div class="font-semibold text-primary">' + (idx + 1) + ". " + escapeHtml(fx.title) + "</div>" +
            '<div class="text-secondary leading-relaxed">' + escapeHtml(fx.explanation) + "</div>" +
          "</div>";
      });
      html += "</div>";

      // Model Revision + Listen Button
      window._lastModelRevision = ev.model_revision || "";
      html +=
        '<div class="feedback-box feedback-success stack-2 hanzi-text">' +
          '<div class="flex items-center justify-between gap-2">' +
            '<span class="font-semibold">Contoh Revisi Natural Standar Ujian:</span>' +
            '<button type="button" onclick="playLastModelRevision()" class="btn-secondary">Dengar Revisi</button>' +
          "</div>" +
          "<p>" + escapeHtml(ev.model_revision) + "</p>" +
        "</div>";

      var outBox = document.getElementById("writingResultState");
      outBox.innerHTML = html;
      document.getElementById("writingLoadingState").classList.add("hidden");
      outBox.classList.remove("hidden");

      applyBootstrapState(res.bootstrap, false);
      notify("Evaluasi rubrik selesai. Elo Writing diperbarui ke " + Math.round(res.new_writing_elo) + ".");
    } catch (err) {
      document.getElementById("writingLoadingState").classList.add("hidden");
      document.getElementById("writingIdleState").classList.remove("hidden");
      notify("Gagal mengevaluasi tulisan: " + err.message);
    } finally {
      document.getElementById("btnEvalWriting").disabled = false;
    }
  };

  window.playLastModelRevision = function () {
    if (window._lastModelRevision) {
      playOfflineTts(state.track, window._lastModelRevision, "1.0x");
    }
  };

  // 2.6 Speaking Coach & 16kHz Mono PCM WAV Microphone Recorder
  function renderSpeakingStudio() {
    var prompts = (state.bootstrap.studio && state.bootstrap.studio.speakingPrompts) || [];
    if (!prompts.length) return;
    var sp = prompts[0];
    document.getElementById("speakingTaskTag").textContent = sp.tag;
    document.getElementById("speakingPromptTitle").textContent = sp.prompt;
    document.getElementById("speakingFallbackInput").value = "";
    document.getElementById("speakingResultBox").classList.add("hidden");
  }

  window.playSpeakingModelAudio = function () {
    var prompts = (state.bootstrap.studio && state.bootstrap.studio.speakingPrompts) || [];
    if (!prompts.length) return;
    playOfflineTts(state.track, prompts[0].model_answer, "1.0x");
  };

  window.fillSampleSpeakingText = function () {
    var prompts = (state.bootstrap.studio && state.bootstrap.studio.speakingPrompts) || [];
    if (!prompts.length) return;
    document.getElementById("speakingFallbackInput").value = prompts[0].model_answer;
  };

  window.submitSpeakingTextFallback = async function () {
    var inp = document.getElementById("speakingFallbackInput");
    if (!inp.value.trim()) fillSampleSpeakingText();
    var promptText = document.getElementById("speakingPromptTitle").textContent;
    document.getElementById("speakingStateLabel").textContent = "Mengevaluasi struktur jawaban lisan...";
    try {
      var res = await apiJson("/api/speaking/evaluate-text", {
        method: "POST",
        body: JSON.stringify({
          track: state.track,
          prompt_text: promptText,
          transcript_text: inp.value.trim()
        })
      });
      renderSpeakingFeedback(res);
      applyBootstrapState(res.bootstrap, false);
    } catch (err) {
      notify("Gagal menilai simulasi Speaking: " + err.message);
    }
  };

  function encodePcm16Wav(float32Chunks, sampleRate) {
    var totalLen = 0;
    float32Chunks.forEach(function (c) {
      totalLen += c.length;
    });
    var buffer = new ArrayBuffer(44 + totalLen * 2);
    var view = new DataView(buffer);

    function writeAscii(offset, str) {
      for (var i = 0; i < str.length; i++) {
        view.setUint8(offset + i, str.charCodeAt(i));
      }
    }

    writeAscii(0, "RIFF");
    view.setUint32(4, 36 + totalLen * 2, true);
    writeAscii(8, "WAVE");
    writeAscii(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // Mono
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeAscii(36, "data");
    view.setUint32(40, totalLen * 2, true);

    var offset = 44;
    float32Chunks.forEach(function (chunk) {
      for (var i = 0; i < chunk.length; i++) {
        var s = Math.max(-1, Math.min(1, chunk[i]));
        view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
        offset += 2;
      }
    });
    return new Blob([buffer], { type: "audio/wav" });
  }

  window.toggleSpeakingRecord = async function () {
    var btnText = document.getElementById("btnRecordText");
    var statusLbl = document.getElementById("speakingStateLabel");
    var resBox = document.getElementById("speakingResultBox");

    if (!state.mic.recording) {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        notify("Browser ini tidak menyediakan akses mikrofon. Gunakan kotak simulasi transkrip di bawah.");
        return;
      }
      try {
        var stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        var AudioCtx = window.AudioContext || window.webkitAudioContext;
        var audioCtx = new AudioCtx({ sampleRate: 16000 });
        var source = audioCtx.createMediaStreamSource(stream);
        var processor = audioCtx.createScriptProcessor(4096, 1, 1);
        var chunks = [];

        processor.onaudioprocess = function (ev) {
          if (!state.mic.recording) return;
          var inputData = ev.inputBuffer.getChannelData(0);
          chunks.push(new Float32Array(inputData));
        };

        source.connect(processor);
        processor.connect(audioCtx.destination);

        state.mic = {
          recording: true,
          audioCtx: audioCtx,
          mediaStream: stream,
          processor: processor,
          source: source,
          pcmChunks: chunks,
          sampleRate: audioCtx.sampleRate,
          seconds: 0,
          timerId: null
        };

        resBox.classList.add("hidden");
        btnText.textContent = "Hentikan & Analisis Rekaman";
        statusLbl.textContent = "Sedang merekam mikrofon... (00:00 • Berbicaralah dengan tenang)";
        state.mic.timerId = setInterval(function () {
          state.mic.seconds += 1;
          statusLbl.textContent =
            "Sedang merekam mikrofon... (" +
            formatSeconds(state.mic.seconds) +
            " • Berbicaralah dengan tenang)";
        }, 1000);
      } catch (err) {
        notify("Izin mikrofon ditolak atau perangkat tidak tersedia. Gunakan kotak simulasi di bawah.");
      }
    } else {
      // Stop recording & upload 16kHz PCM WAV to faster-whisper CPU int8
      clearInterval(state.mic.timerId);
      state.mic.recording = false;
      btnText.textContent = "Mulai Rekam Jawaban";
      statusLbl.textContent = "Memproses transkrip suara via faster-whisper (CPU int8 • 0 MB VRAM)...";

      try {
        if (state.mic.processor) state.mic.processor.disconnect();
        if (state.mic.source) state.mic.source.disconnect();
        if (state.mic.mediaStream) {
          state.mic.mediaStream.getTracks().forEach(function (t) {
            t.stop();
          });
        }
        if (state.mic.audioCtx) await state.mic.audioCtx.close();
      } catch (e) {}

      var wavBlob = encodePcm16Wav(state.mic.pcmChunks, state.mic.sampleRate || 16000);
      var formData = new FormData();
      formData.append("track", state.track);
      formData.append("prompt_text", document.getElementById("speakingPromptTitle").textContent);
      formData.append("audio", wavBlob, "speaking_16k.wav");

      try {
        var resp = await fetch("/api/audio/stt", { method: "POST", body: formData });
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        var data = await resp.json();
        renderSpeakingFeedback(data);
        applyBootstrapState(data.bootstrap, false);
      } catch (err) {
        statusLbl.textContent = "Mikrofon Lokal Siap";
        notify("Gagal memproses rekaman: " + err.message);
      }
    }
  };

  function renderSpeakingFeedback(data) {
    var stt = data.stt || {};
    var ev = data.evaluation || {};
    var statusLbl = document.getElementById("speakingStateLabel");
    statusLbl.textContent =
      "Evaluasi Selesai • Tempo Bicara: " +
      (stt.tempo_value || 0) +
      " " +
      (stt.tempo_unit || "kata/menit") +
      " (" +
      (stt.tempo_status || "Stabil") +
      ")";

    var fixesHtml = (ev.layman_fixes || [])
      .map(function (fx) {
        return "<div><strong>" + escapeHtml(fx.title) + ":</strong> " + escapeHtml(fx.explanation) + "</div>";
      })
      .join("");

    var resBox = document.getElementById("speakingResultBox");
    resBox.innerHTML =
      '<div class="card-subtle p-3 stack-2 hanzi-text">' +
        '<div class="flex items-center justify-between gap-2">' +
          '<span class="font-semibold text-primary">Transkrip Suara Kamu:</span>' +
          '<span class="badge tabular">Jeda Panjang: ' + (stt.long_pauses || 0) + "x</span>" +
        "</div>" +
        '<p class="text-secondary">' +
          escapeHtml(stt.transcript || "(Tidak ada suara terdeteksi)") +
        "</p>" +
      "</div>" +
      '<div class="feedback-box feedback-success stack-2 hanzi-text">' +
        '<div class="font-semibold">Analisis Speaking (' + escapeHtml(ev.estimated_score_headline || "Rubrik Resmi") + "):</div>" +
        fixesHtml +
        '<div style="padding-top:4px;"><strong>Contoh Kalimat Rujukan:</strong> ' +
          escapeHtml(ev.model_revision || "") +
        "</div>" +
      "</div>";
    resBox.classList.remove("hidden");
  }

  // =========================================================================
  // VIEW 3: DISTRACTION-FREE OFFICIAL CBT EXAMINATION SUITE
  // =========================================================================
  function renderExamLobbyHistory() {
    if (!state.bootstrap || !state.bootstrap.exams) return;
    var attempts = state.bootstrap.exams.recentAttempts || [];
    var sec = document.getElementById("recentExamsSection");
    if (!attempts.length) {
      sec.classList.add("hidden");
      return;
    }
    sec.classList.remove("hidden");
    var html =
      '<table class="editorial-table"><thead><tr>' +
      '<th scope="col">Paket Simulasi</th>' +
      '<th scope="col">Skor Resmi</th>' +
      '<th scope="col">Konversi CEFR</th>' +
      '<th scope="col">Objektif</th>' +
      "</tr></thead><tbody>";
    attempts.forEach(function (a) {
      html +=
        "<tr>" +
          '<td class="font-medium text-primary">' + escapeHtml(a.exam_title) + "</td>" +
          '<td class="tabular font-semibold text-navy">' + escapeHtml(a.headline_score) + "</td>" +
          '<td class="text-secondary">' + escapeHtml(a.secondary_score) + "</td>" +
          '<td class="tabular text-secondary">' + a.mcq_correct + " / " + a.mcq_total + "</td>" +
        "</tr>";
    });
    html += "</tbody></table>";
    document.getElementById("recentExamsTableWrap").innerHTML = html;
  }

  function getExamConfig(examType) {
    if (!state.bootstrap || !state.bootstrap.exams || !state.bootstrap.exams.catalog) return null;
    return state.bootstrap.exams.catalog[examType] || null;
  }

  window.launchActiveExam = function (examType) {
    var cfg = getExamConfig(examType);
    if (!cfg) {
      notify("Paket ujian belum dimuat.");
      return;
    }
    stopAudioPlayback();

    state.exam = {
      active: true,
      submitting: false,
      type: examType,
      qIndex: 0,
      secondsLeft: cfg.duration_sec || 900,
      totalSeconds: cfg.duration_sec || 900,
      timerId: null,
      audioPlayedMap: {},
      answers: {},
      bookmarks: {}
    };

    document.getElementById("examLobby").classList.add("hidden");
    document.getElementById("examResultsView").classList.add("hidden");
    var shell = document.getElementById("examActiveShell");
    shell.classList.remove("hidden");
    shell.style.display = "flex";
    document.getElementById("activeExamTitle").textContent = cfg.title;

    updateChromeVisibility();
    renderActiveExamQuestion();

    clearInterval(state.exam.timerId);
    updateExamTimerDisplay();
    state.exam.timerId = setInterval(function () {
      if (state.exam.secondsLeft > 0) {
        state.exam.secondsLeft--;
        updateExamTimerDisplay();
      } else {
        finishActiveExam();
      }
    }, 1000);
  };

  function updateExamTimerDisplay() {
    document.getElementById("activeExamTimer").textContent = formatSeconds(state.exam.secondsLeft);
    var chip = document.getElementById("examTimerChip");
    chip.classList.toggle("is-urgent", state.exam.secondsLeft < 120);
  }

  window.exitExamToLobby = function () {
    clearInterval(state.exam.timerId);
    stopAudioPlayback();
    state.exam.active = false;
    var shell = document.getElementById("examActiveShell");
    shell.classList.add("hidden");
    shell.style.display = "";
    document.getElementById("examResultsView").classList.add("hidden");
    document.getElementById("examLobby").classList.remove("hidden");
    updateChromeVisibility();
  };

  function renderActiveExamQuestion() {
    var cfg = getExamConfig(state.exam.type);
    if (!cfg) return;
    var idx = state.exam.qIndex;
    var q = cfg.questions[idx];
    var total = cfg.questions.length;

    document.getElementById("activeExamProgressText").textContent = "Soal " + (idx + 1) + " dari " + total;
    document.getElementById("activeExamProgressBar").style.width =
      Math.round(((idx + 1) / total) * 100) + "%";

    // Question Navigation Pills
    var pills = document.getElementById("examQuestionNavPills");
    pills.innerHTML = "";
    for (var i = 0; i < total; i++) {
      (function (qNum) {
        var answered = state.exam.answers[qNum] !== undefined && state.exam.answers[qNum] !== "";
        var flagged = !!state.exam.bookmarks[qNum];
        var isCur = qNum === idx;

        var btn = document.createElement("button");
        btn.type = "button";
        btn.className =
          "q-pill tabular" +
          (isCur ? " is-current" : "") +
          (flagged ? " is-flagged" : "") +
          (answered ? " is-answered" : "");
        btn.textContent = String(qNum + 1) + (flagged ? "*" : "");
        btn.setAttribute(
          "aria-label",
          "Soal " +
            (qNum + 1) +
            (flagged ? " ditandai" : "") +
            (answered ? " sudah dijawab" : " belum dijawab")
        );
        btn.onclick = function () {
          state.exam.qIndex = qNum;
          renderActiveExamQuestion();
        };
        pills.appendChild(btn);
      })(i);
    }

    var isBookmarked = !!state.exam.bookmarks[idx];
    document.getElementById("bookmarkBtnLabel").textContent = isBookmarked
      ? "Ditandai untuk Tinjauan"
      : "Tandai Soal (Bookmark)";

    // Stimulus & Single-Play Exam Audio
    document.getElementById("examStimulusHeader").textContent = q.header;
    document.getElementById("examStimulusBody").innerHTML = q.stimulus_html;

    var audWidget = document.getElementById("examAudioWidget");
    if (q.audio) {
      audWidget.classList.remove("hidden");
      var used = !!state.exam.audioPlayedMap[idx];
      var audBtn = document.getElementById("examAudioPlayBtn");
      audBtn.textContent = used ? "Audio Telah Diputar (1/1)" : "Putar Audio Ujian";
      audBtn.disabled = used;
      document.getElementById("examAudioStatus").textContent = used
        ? "Kesempatan putar habis (1/1 sesuai standar ujian CBT)."
        : "Kesempatan putar: 1 kali (tidak dapat diulang).";
    } else {
      audWidget.classList.add("hidden");
    }

    // Question & Answer Input
    document.getElementById("examQuestionPrompt").textContent = q.prompt;
    var ansBox = document.getElementById("examAnswerContainer");
    ansBox.innerHTML = "";

    if (q.type === "mcq") {
      q.options.forEach(function (optText, optIdx) {
        var chosen = state.exam.answers[idx] === optIdx;
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "choice-btn hanzi-text" + (chosen ? " is-selected" : "");
        var letter = ["A", "B", "C", "D"][optIdx] || String(optIdx + 1);
        btn.innerHTML =
          '<span class="font-semibold tabular">' + letter + ".</span>" +
          "<span>" + escapeHtml(optText) + "</span>";
        btn.onclick = function () {
          state.exam.answers[idx] = optIdx;
          renderActiveExamQuestion();
        };
        ansBox.appendChild(btn);
      });
    } else {
      var wrap = document.createElement("div");
      wrap.className = "stack-2";
      var ta = document.createElement("textarea");
      ta.rows = 8;
      ta.className = "editorial-textarea hanzi-text";
      ta.placeholder = "Ketik jawaban tertulis ujian Anda di sini (tanpa bantuan AI)...";
      ta.value = state.exam.answers[idx] || "";

      var counter = document.createElement("div");
      counter.className = "text-xs text-muted tabular";
      var updateCnt = function () {
        var v = ta.value.trim();
        var count = !v
          ? 0
          : cfg.track === "en"
          ? v.split(/\s+/).length
          : v.replace(/\s+/g, "").length;
        counter.textContent = "Panjang jawaban: " + count + (cfg.track === "en" ? " kata" : " karakter");
      };
      updateCnt();

      ta.oninput = function () {
        state.exam.answers[idx] = ta.value;
        updateCnt();
      };
      wrap.appendChild(ta);
      wrap.appendChild(counter);
      ansBox.appendChild(wrap);
    }

    document.getElementById("btnPrevQ").disabled = idx === 0;
    document.getElementById("btnNextQ").textContent =
      idx === total - 1 ? "Tinjau Answer Sheet" : "Soal Berikutnya";
  }

  window.stepExamQuestion = function (delta) {
    var cfg = getExamConfig(state.exam.type);
    if (!cfg) return;
    var next = state.exam.qIndex + delta;
    if (next >= cfg.questions.length) {
      openAnswerSheetModal();
      return;
    }
    if (next >= 0) {
      state.exam.qIndex = next;
      renderActiveExamQuestion();
    }
  };

  window.toggleExamBookmark = function () {
    var idx = state.exam.qIndex;
    state.exam.bookmarks[idx] = !state.exam.bookmarks[idx];
    renderActiveExamQuestion();
  };

  window.playExamStimulusAudio = function () {
    var cfg = getExamConfig(state.exam.type);
    if (!cfg) return;
    var idx = state.exam.qIndex;
    var q = cfg.questions[idx];
    if (!q || !q.audio || state.exam.audioPlayedMap[idx]) return;

    state.exam.audioPlayedMap[idx] = true;
    renderActiveExamQuestion();
    playOfflineTts(cfg.track, q.audio_script, "1.0x");
  };

  window.openAnswerSheetModal = function () {
    var cfg = getExamConfig(state.exam.type);
    if (!cfg || !sheetDialog) return;
    var grid = document.getElementById("answerSheetGrid");
    grid.innerHTML = "";

    cfg.questions.forEach(function (q, qIdx) {
      var ans = state.exam.answers[qIdx];
      var hasAns = ans !== undefined && String(ans).trim() !== "";
      var flag = !!state.exam.bookmarks[qIdx];
      var row = document.createElement("div");
      row.className = "card p-3 flex items-center justify-between gap-2";
      row.innerHTML =
        "<div>" +
          '<span class="font-semibold text-primary tabular">Soal ' + (qIdx + 1) + "</span>" +
          (flag ? ' <span class="badge badge-warn" style="margin-left:6px;">Bookmarked</span>' : "") +
        "</div>" +
        '<div class="flex items-center gap-2">' +
          '<span class="' + (hasAns ? "text-success font-medium" : "text-muted") + '">' +
            (hasAns ? "Terjawab" : "Belum dijawab") +
          "</span>" +
          '<button type="button" class="btn-secondary">Buka</button>' +
        "</div>";
      row.querySelector("button").onclick = function () {
        state.exam.qIndex = qIdx;
        sheetDialog.close();
        renderActiveExamQuestion();
      };
      grid.appendChild(row);
    });
    sheetDialog.showModal();
  };

  window.finishActiveExam = async function () {
    if (state.exam.submitting) return;
    state.exam.submitting = true;
    clearInterval(state.exam.timerId);
    stopAudioPlayback();

    var spentSec = Math.max(15, state.exam.totalSeconds - state.exam.secondsLeft);
    var submitBtn = document.getElementById("btnSubmitExamTop");
    submitBtn.disabled = true;
    submitBtn.textContent = "Menilai Ujian...";

    try {
      var res = await apiJson("/api/exams/submit", {
        method: "POST",
        body: JSON.stringify({
          exam_id: state.exam.type,
          duration_sec: spentSec,
          answers: state.exam.answers
        })
      });

      state.exam.active = false;
      var shell = document.getElementById("examActiveShell");
      shell.classList.add("hidden");
      shell.style.display = "";
      updateChromeVisibility();

      renderExamResultsReport(res.result);
      applyBootstrapState(res.bootstrap, false);
      notify("Rapor simulasi ujian disimpan ke SQLite data/lexxora.db.");
    } catch (err) {
      notify("Gagal menilai ujian: " + err.message);
    } finally {
      state.exam.submitting = false;
      submitBtn.disabled = false;
      submitBtn.textContent = "Selesai & Nilai";
    }
  };

  function renderExamResultsReport(r) {
    var spentMin = Math.max(1, Math.round((r.duration_sec || 60) / 60));
    var rowsHtml = (r.review_items || [])
      .map(function (item) {
        var badgeCls = item.is_correct ? "badge-local" : "badge-warn";
        return (
          '<div class="p-4 stack-2">' +
            '<div class="flex flex-wrap items-center justify-between gap-2 text-xs">' +
              '<span class="font-semibold text-primary">' + escapeHtml(item.header) + "</span>" +
              '<span class="badge ' + badgeCls + '">' + escapeHtml(item.status_label) + "</span>" +
            "</div>" +
            '<p class="text-xs text-primary font-medium hanzi-text">' + escapeHtml(item.prompt) + "</p>" +
            '<p class="text-xs text-muted hanzi-text">Jawabanmu: <strong>' + escapeHtml(item.user_answer) + "</strong></p>" +
            '<p class="text-xs text-secondary leading-relaxed hanzi-text"><strong>Pembahasan Ramah Awam:</strong> ' +
              escapeHtml(item.explanation) +
            "</p>" +
          "</div>"
        );
      })
      .join("");

    var resView = document.getElementById("examResultsView");
    resView.innerHTML =
      '<div class="flex flex-wrap items-center justify-between gap-3 section-divider-bottom">' +
        "<div>" +
          '<div class="kicker">Hasil Simulasi &amp; Analisis Performa Resmi</div>' +
          '<h1 class="text-xl font-semibold text-primary" style="margin-top:2px;">' + escapeHtml(r.exam_title) + "</h1>" +
          '<p class="text-xs text-secondary" style="margin-top:2px;">' + escapeHtml(r.secondary_score) + "</p>" +
        "</div>" +
        '<div class="flex items-center gap-2">' +
          '<button type="button" onclick="exitExamToLobby()" class="btn-secondary">Daftar Paket Ujian</button>' +
          '<button type="button" onclick="navigateView(\'learn\')" class="btn-primary">Latih Topik Lemah</button>' +
        "</div>" +
      "</div>" +
      '<div class="grid-stats-3">' +
        '<div class="card p-4"><div class="text-xs text-muted">Estimasi Skor Resmi</div><div class="text-base font-semibold text-primary tabular" style="margin-top:4px;">' +
          escapeHtml(r.headline_score) +
        "</div></div>" +
        '<div class="card p-4"><div class="text-xs text-muted">Ketepatan Soal Objektif</div><div class="text-base font-semibold text-primary tabular" style="margin-top:4px;">' +
          r.mcq_correct +
          " / " +
          r.mcq_total +
          " Benar</div></div>" +
        '<div class="card p-4"><div class="text-xs text-muted">Durasi Pengerjaan</div><div class="text-base font-semibold text-primary tabular" style="margin-top:4px;">' +
          spentMin +
          " menit</div></div>" +
      "</div>" +
      '<div class="card" style="overflow:hidden;">' +
        '<div class="card-header"><h2 class="text-xs font-semibold text-primary">Tinjauan Jawaban &amp; Pembahasan Bebas Jargon</h2><span class="text-xs text-muted">Tersimpan di lexxora.db</span></div>' +
        '<div class="divide-list">' + rowsHtml + "</div>" +
      "</div>";

    resView.classList.remove("hidden");
  }

  // Boot application
  loadBootstrap();
})();
