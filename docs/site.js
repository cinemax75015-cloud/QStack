/* ============================================================================
   QStack — Résolution dynamique des liens GitHub / Releases & filtre Manuel
   Fonctionne automatiquement sur GitHub Pages (<owner>.github.io/<repo>/)
   ou via la constante FALLBACK_GITHUB_REPO si hébergé sur domaine personnalisé.
   ============================================================================ */

(function () {
  "use strict";

  // Personnalisez cette constante uniquement si vous hébergez docs/ hors GitHub Pages.
  var FALLBACK_GITHUB_REPO = window.QSTACK_GITHUB_REPO || "cinemax75015-cloud/QStack";

  function detectGitHubRepo() {
    var host = (window.location.hostname || "").toLowerCase();
    var parts = (window.location.pathname || "/").split("/").filter(Boolean);
    if (host.endsWith(".github.io")) {
      var owner = host.slice(0, -".github.io".length);
      var repo = parts.length > 0 ? parts[0] : "QStack";
      if (owner) {
        return owner + "/" + repo;
      }
    }
    return FALLBACK_GITHUB_REPO;
  }

  function applyBaseLinks(repo) {
    var repoUrl = "https://github.com/" + repo;
    var latestUrl = repoUrl + "/releases/latest";
    var releasesUrl = repoUrl + "/releases";

    document.querySelectorAll("[data-gh-repo]").forEach(function (el) {
      el.setAttribute("href", repoUrl);
    });
    document.querySelectorAll("[data-gh-releases]").forEach(function (el) {
      el.setAttribute("href", releasesUrl);
    });
    document.querySelectorAll("[data-gh-latest]").forEach(function (el) {
      el.setAttribute("href", latestUrl);
    });
  }

  function hydrateLatestReleaseAssets(repo) {
    if (!repo || repo.indexOf("VOTRE_COMPTE/") === 0 || !window.fetch) {
      return;
    }
    fetch("https://api.github.com/repos/" + repo + "/releases/latest", {
      headers: { Accept: "application/vnd.github+json" },
    })
      .then(function (resp) {
        if (!resp.ok) throw new Error("No release yet");
        return resp.json();
      })
      .then(function (data) {
        var tag = data.tag_name || "";
        var assets = Array.isArray(data.assets) ? data.assets : [];

        if (tag) {
          document.querySelectorAll("[data-release-tag]").forEach(function (el) {
            el.textContent = tag;
          });
        }

        function findAsset(pattern) {
          return assets.find(function (a) {
            return a && typeof a.name === "string" && pattern.test(a.name);
          });
        }

        var winSetupAsset = findAsset(/Setup.*\.exe$/i);
        var winAsset = findAsset(/Windows.*\.zip$/i);
        var macAsset = findAsset(/macOS.*\.zip$/i);
        var linAsset = findAsset(/Linux.*\.tar\.gz$/i);
        var sumAsset = findAsset(/SHA256SUMS\.txt$/i);

        function bindAsset(selector, asset) {
          if (!asset || !asset.browser_download_url) return;
          document.querySelectorAll(selector).forEach(function (el) {
            el.setAttribute("href", asset.browser_download_url);
            el.setAttribute("title", asset.name);
          });
        }

        bindAsset("[data-dl-windows-setup]", winSetupAsset || winAsset);
        bindAsset("[data-dl-windows]", winAsset);
        bindAsset("[data-dl-macos]", macAsset);
        bindAsset("[data-dl-linux]", linAsset);
        bindAsset("[data-dl-checksums]", sumAsset);
      })
      .catch(function () {
        // Repli silencieux sur la page /releases/latest
      });
  }

  function initManualSearch() {
    var input = document.getElementById("manual-search");
    if (!input) return;
    var sections = Array.prototype.slice.call(document.querySelectorAll(".manual-section"));
    var tocLinks = Array.prototype.slice.call(document.querySelectorAll(".toc-list a"));

    input.addEventListener("input", function () {
      var q = (input.value || "").trim().toLowerCase();
      sections.forEach(function (sec) {
        var match = !q || (sec.textContent || "").toLowerCase().indexOf(q) !== -1;
        sec.style.display = match ? "" : "none";
      });
      tocLinks.forEach(function (a) {
        var href = a.getAttribute("href") || "";
        var target = href.startsWith("#") ? document.getElementById(href.slice(1)) : null;
        if (target) {
          a.parentElement.style.display = target.style.display === "none" ? "none" : "";
        }
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var repo = detectGitHubRepo();
    applyBaseLinks(repo);
    hydrateLatestReleaseAssets(repo);
    initManualSearch();
  });
})();
