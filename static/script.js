function startScan() {
    var official = document.getElementById("official-url").value;
    var suspect = document.getElementById("suspect-url").value;

    // Check if both URLs are filled
    if (!official || !suspect) {
        document.getElementById("error-msg").textContent = "Please enter both URLs.";
        document.getElementById("error-msg").classList.remove("hidden");
        return;
    }

    // Hide old results/errors, show loading
    document.getElementById("error-msg").classList.add("hidden");
    document.getElementById("results").classList.add("hidden");
    document.getElementById("loading").classList.remove("hidden");
    document.getElementById("scan-btn").disabled = true;

    // Send request to Flask backend
    fetch("/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ official: official, suspect: suspect })
    })
    .then(function (res) { return res.json(); })
    .then(function (data) {
        // Hide loading
        document.getElementById("loading").classList.add("hidden");
        document.getElementById("scan-btn").disabled = false;

        if (data.error) {
            document.getElementById("error-msg").textContent = data.error;
            document.getElementById("error-msg").classList.remove("hidden");
            return;
        }

        // Fill overall average score
        document.getElementById("overall-avg-score").textContent = data.overall_avg_score + "%";

        // Fill counts
        document.getElementById("suspect-count").textContent = data.suspect_count;
        document.getElementById("official-count").textContent = data.official_count;

        // Fill one-time domain-level scores (shown ONCE)
        document.getElementById("ssl-risk").textContent = data.ssl_risk;
        document.getElementById("domain-risk").textContent = data.domain_risk;
        document.getElementById("favicon-sim").textContent = data.favicon_sim;

        // Fill per-suspect results
        var container = document.getElementById("suspect-results");
        container.innerHTML = "";

        for (var s = 0; s < data.suspect_results.length; s++) {
            var sr = data.suspect_results[s];
            var res = sr.result;

            // Suspect card wrapper
            var card = document.createElement("div");
            card.className = "suspect-card";

            // Header row: suspect URL + final score
            var header = document.createElement("div");
            header.className = "suspect-header";
            header.innerHTML =
                '<div class="suspect-title">' +
                    '<span class="suspect-index">' + (s + 1) + '</span>' +
                    '<span class="suspect-url-text">' + sr.suspect_url + '</span>' +
                '</div>' +
                '<div class="suspect-final-score">' + res.final_score + '%</div>';

            // Toggle detail on click
            header.setAttribute("data-index", s);
            header.onclick = function () {
                var idx = this.getAttribute("data-index");
                var detail = document.getElementById("suspect-detail-" + idx);
                detail.classList.toggle("hidden");
                this.classList.toggle("expanded");
            };
            card.appendChild(header);

            // Detail section (hidden by default)
            var detail = document.createElement("div");
            detail.id = "suspect-detail-" + s;
            detail.className = "suspect-detail hidden";

            // Breakdown table
            var breakdownHtml =
                '<div class="suspect-breakdown">' +
                    '<span class="section-label">Per-Page Score Breakdown (Avg across all official pages)</span>' +
                    '<table class="breakdown-table">';
            for (var j = 0; j < res.breakdown.length; j++) {
                var b = res.breakdown[j];
                breakdownHtml += "<tr><td>" + b.name + "</td><td>" + b.score + "%</td><td>wt: " + b.weight + "%</td></tr>";
            }
            breakdownHtml += '</table></div>';

            // Per-official-page comparison tables
            var pagesHtml = '<span class="section-label" style="margin-top:16px;display:block;">Per Official Page Comparisons</span>';
            for (var i = 0; i < res.pages.length; i++) {
                var pg = res.pages[i];
                pagesHtml +=
                    '<table class="page-table">' +
                        '<caption>Official ' + (i + 1) + ': ' + pg.official + '</caption>' +
                        '<tr><td>Content Text Risk</td><td>' + pg.content_risk + '</td></tr>' +
                        '<tr><td>Screenshot Score</td><td>' + pg.screenshot + '</td></tr>' +
                        '<tr><td>HTML Structure</td><td>' + pg.html + '%</td></tr>' +
                        '<tr><td>Resource Clone Score</td><td>' + pg.clone_score + '</td></tr>' +
                        '<tr><td>Org Copy Score</td><td>' + pg.org_score + '</td></tr>' +
                    '</table>';
            }

            detail.innerHTML = breakdownHtml + pagesHtml;
            card.appendChild(detail);
            container.appendChild(card);
        }

        // Show results
        document.getElementById("results").classList.remove("hidden");
    })
    .catch(function (err) {
        document.getElementById("loading").classList.add("hidden");
        document.getElementById("scan-btn").disabled = false;
        document.getElementById("error-msg").textContent = "Something went wrong: " + err;
        document.getElementById("error-msg").classList.remove("hidden");
    });
}
