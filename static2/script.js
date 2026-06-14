function startScan() {
    var official = document.getElementById("official-url").value;
    var suspect = document.getElementById("suspect-url").value;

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

    fetch("/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ official: official, suspect: suspect })
    })
    .then(function (res) { return res.json(); })
    .then(function (data) {
        document.getElementById("loading").classList.add("hidden");
        document.getElementById("scan-btn").disabled = false;

        if (data.error) {
            document.getElementById("error-msg").textContent = data.error;
            document.getElementById("error-msg").classList.remove("hidden");
            return;
        }

        // Final score
        document.getElementById("final-score").textContent = data.final_score + "%";

        // Other risk scores (SSL & Domain)
        document.getElementById("ssl-risk").textContent = data.ssl_risk;
        document.getElementById("domain-risk").textContent = data.domain_risk;

        // Clone detection breakdown table
        var breakdownContainer = document.getElementById("breakdown-section");
        var html = '<table class="breakdown-table">';
        for (var j = 0; j < data.breakdown.length; j++) {
            var b = data.breakdown[j];
            html += "<tr><td>" + b.name + "</td><td>" + b.score + "%</td><td>wt: " + b.weight + "%</td></tr>";
        }
        html += "</table>";
        breakdownContainer.innerHTML = html;

        // Raw per-page comparison scores
        var pageContainer = document.getElementById("page-scores");
        var pagesHtml = "";
        for (var i = 0; i < data.pages.length; i++) {
            var pg = data.pages[i];
            pagesHtml +=
                '<table class="page-table">' +
                    '<caption>Official: ' + pg.official + '</caption>' +
                    '<tr><td>Content Text Risk</td><td>' + pg.content_risk + '</td></tr>' +
                    '<tr><td>Screenshot Score</td><td>' + pg.screenshot + '</td></tr>' +
                    '<tr><td>HTML Structure</td><td>' + pg.html + '%</td></tr>' +
                    '<tr><td>Resource Clone Score</td><td>' + pg.clone_score + '</td></tr>' +
                    '<tr><td>Org Copy Score</td><td>' + pg.org_score + '</td></tr>' +
                    '<tr><td>Favicon Similarity</td><td>' + data.favicon_sim + '</td></tr>' +
                '</table>';
        }
        pageContainer.innerHTML = pagesHtml;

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
