"use strict";

(function () {
    const html = value => String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[char]);

    function page(title, description, body) {
        return `<section class="navigation-page">
            <div class="navigation-page-heading">
                <p class="navigation-page-eyebrow">SCHOLARAI WORKSPACE</p>
                <h1>${html(title)}</h1>
                <p class="navigation-page-description">${html(description)}</p>
            </div>${body}</section>`;
    }

    function renderDocuments() {
        const markup = page("My Documents", "Upload course PDFs, track processing, and ask questions grounded in their content.", `
            <div class="feature-grid">
                <article class="feature-card">
                    <h2>Upload a PDF</h2>
                    <p>PDFs up to 20 MB and 100 pages are supported.</p>
                    <form id="document-upload-form" class="feature-form">
                        <label for="document-file">Choose a study document</label>
                        <input id="document-file" name="file" type="file" accept="application/pdf,.pdf" required>
                        <button class="search-submit" type="submit">Upload and process</button>
                    </form>
                    <p id="document-upload-status" class="feature-status" role="status"></p>
                </article>
                <article class="feature-card">
                    <h2>Your library</h2>
                    <div id="document-list" class="feature-list" aria-live="polite">Loading documents…</div>
                </article>
            </div>
            <article class="feature-card feature-wide">
                <h2>Ask your documents</h2>
                <p>Answers are based on processed PDFs and include page references where available.</p>
                <form id="document-question-form" class="feature-form">
                    <label for="document-scope">Source</label>
                    <select id="document-scope" name="document_id"><option value="">All processed documents</option></select>
                    <label for="document-question">Question</label>
                    <textarea id="document-question" name="query" rows="3" maxlength="10000" required placeholder="Ask a question about your study material"></textarea>
                    <button class="search-submit" type="submit">Ask ScholarAI</button>
                </form>
                <div id="document-answer" class="feature-answer" aria-live="polite"></div>
            </article>`);
        queueMicrotask(loadDocuments);
        return markup;
    }

    async function loadDocuments() {
        const list = document.getElementById("document-list");
        const scope = document.getElementById("document-scope");
        if (!list || !scope) return;
        try {
            const result = await window.ScholarAIAPI.listDocuments();
            const docs = result.items || [];
            list.innerHTML = docs.length ? docs.map(doc => `
                <div class="feature-list-item">
                    <div><strong>${html(doc.original_filename)}</strong>
                    <span>${html(doc.processing_status)}${doc.page_count ? ` · ${doc.page_count} pages` : ""}</span></div>
                </div>`).join("") : "<p>No documents yet. Upload a PDF to get started.</p>";
            scope.innerHTML = '<option value="">All processed documents</option>' + docs
                .filter(doc => doc.processing_status === "completed")
                .map(doc => `<option value="${html(doc.id)}">${html(doc.original_filename)}</option>`).join("");
        } catch (error) {
            list.textContent = error.message || "Your document library could not be loaded.";
        }
    }

    async function waitForDocument(id, statusNode) {
        for (let attempt = 0; attempt < 30; attempt += 1) {
            const status = await window.ScholarAIAPI.getDocumentStatus(id);
            if (status.processing_status === "completed") {
                statusNode.textContent = "PDF processed. You can ask questions about it now.";
                await loadDocuments();
                return;
            }
            if (status.processing_status === "failed") {
                throw new Error(status.processing_error || "PDF processing failed.");
            }
            statusNode.textContent = `Processing PDF… (${status.processing_status})`;
            await new Promise(resolve => window.setTimeout(resolve, 2000));
        }
        statusNode.textContent = "Processing is still running. Refresh this page in a moment to check its status.";
        await loadDocuments();
    }

    function renderRecommendations(title = "Recommendations") {
        const markup = page(title, "Search academic papers and books. Results are filtered for direct topic matches.", `
            <article class="feature-card feature-form-card">
                <h2>Find learning resources</h2>
                <form id="recommendation-form" class="feature-form feature-inline-form">
                    <label for="recommendation-query">Topic or subject</label>
                    <input id="recommendation-query" name="query" maxlength="2000" required placeholder="e.g. introductory machine learning">
                    <button class="search-submit" type="submit">Find resources</button>
                </form>
                <p id="recommendation-status" class="feature-status" role="status"></p>
                <div id="recommendation-results" class="resource-results" aria-live="polite"></div>
            </article>`);
        return markup;
    }

    function renderOpportunities() {
        return page("Opportunities", "Search current remote roles and internships. Listings link to their original posting.", `
            <article class="feature-card feature-form-card">
                <h2>Find remote roles and internships</h2>
                <form id="opportunity-form" class="feature-form feature-inline-form">
                    <label for="opportunity-query">Role, skill, or field</label>
                    <input id="opportunity-query" name="query" maxlength="300" required placeholder="e.g. data science internship">
                    <button class="search-submit" type="submit">Search opportunities</button>
                </form>
                <p id="opportunity-status" class="feature-status" role="status"></p>
                <div id="opportunity-results" class="resource-results" aria-live="polite"></div>
                <p class="feature-note">Listings come from Jobicy's remote jobs feed. Check each employer page for eligibility and deadlines.</p>
            </article>`);
    }

    async function submitUpload(form) {
        const file = form.elements.file.files?.[0];
        const status = document.getElementById("document-upload-status");
        if (!file || !status) return;
        const button = form.querySelector("button[type=submit]");
        button.disabled = true;
        status.textContent = "Uploading PDF…";
        try {
            const doc = await window.ScholarAIAPI.uploadDocument(file);
            status.textContent = "Upload complete. Preparing document…";
            await loadDocuments();
            await waitForDocument(doc.id, status);
            form.reset();
        } catch (error) {
            status.textContent = error.message || "Upload failed.";
        } finally {
            button.disabled = false;
        }
    }

    async function submitDocumentQuestion(form) {
        const output = document.getElementById("document-answer");
        const button = form.querySelector("button[type=submit]");
        button.disabled = true;
        output.textContent = "Searching your documents and preparing an answer…";
        try {
            const response = await window.ScholarAIAPI.askDocuments(
                form.elements.query.value.trim(), form.elements.document_id.value || null
            );
            const citations = (response.citations || []).map(citation => {
                const pages = citation.page_numbers?.length ? ` · pages ${citation.page_numbers.join(", ")}` : "";
                return `<li>Document ${html(String(citation.document_id).slice(0, 8))}${html(pages)}</li>`;
            }).join("");
            const formattedAnswer = window.ScholarAIFormat?.renderMarkdown
                ? window.ScholarAIFormat.renderMarkdown(response.answer)
                : `<p>${html(response.answer).replace(/\n/g, "<br>")}</p>`;
            const answerLabel = response.grounded
                ? "Answer grounded in your documents"
                : "General AI response (not grounded in your documents)";
            output.innerHTML = `<h3>${answerLabel}</h3>
                ${response.grounded ? "" : '<p class="feature-grounding-note">No matching passage was found in your PDFs. Treat this response as general AI guidance, not as information verified against your documents.</p>'}
                <div class="feature-answer-content">${formattedAnswer}</div>
                ${citations ? `<h4>Sources</h4><ul>${citations}</ul>` : ""}`;
        } catch (error) {
            output.textContent = error.message || "Document question answering is unavailable.";
        } finally {
            button.disabled = false;
        }
    }

    async function submitRecommendations(form) {
        const status = document.getElementById("recommendation-status");
        const resultsNode = document.getElementById("recommendation-results");
        const button = form.querySelector("button[type=submit]");
        button.disabled = true;
        status.textContent = "Searching academic providers and checking topic matches…";
        resultsNode.innerHTML = "";
        const query = form.elements.query.value.trim();
        try {
            const outcomes = await Promise.allSettled([
                window.ScholarAIAPI.discoverResources(query, 8),
                window.ScholarAIAPI.recordLearningActivity({ activity_type: "search_performed", activity_metadata: { query } }),
            ]);
            const response = outcomes[0].status === "fulfilled" ? outcomes[0].value : null;
            if (!response) {
                status.textContent = outcomes[0].reason?.message || "Academic resource search failed.";
            } else {
                status.textContent = `Found ${response.total_results} close topic matches${response.providers_failed?.length ? "; some providers were unavailable" : ""}.`;
            }
            if (!response) return;
            const queryTerms = query.toLowerCase().match(/[a-z0-9]+/g) || [];
            const meaningful = queryTerms.filter(term => term.length > 2);
            const relevant = (response.resources || []).filter(resource => {
                const title = String(resource.title || "").toLowerCase();
                const subject = String(resource.subject || "").toLowerCase();
                const matchCount = meaningful.filter(term => title.includes(term) || subject.includes(term)).length;
                return meaningful.length ? matchCount >= Math.ceil(meaningful.length * 0.5) : true;
            });
            resultsNode.innerHTML = relevant.map(resource => `
                <article class="resource-card">
                    <p class="resource-meta">${html(resource.provider)}${resource.resource_type ? ` · ${html(resource.resource_type)}` : ""}${resource.published_at ? ` · ${html(String(resource.published_at).slice(0, 4))}` : ""}</p>
                    <h3><a href="${html(resource.canonical_url)}" target="_blank" rel="noopener noreferrer">${html(resource.title)}</a></h3>
                    <p>${html(resource.description || "No description provided.")}</p>
                    ${resource.authors?.length ? `<span>By ${html(resource.authors.slice(0, 3).join(", "))}</span>` : ""}
            </article>`).join("") || "<p>No close matches found. Try a more specific topic or different keywords.</p>";
        } catch (error) {
            status.textContent = error.message || "Resource search failed. Please try again.";
        } finally {
            button.disabled = false;
        }
    }

    async function submitOpportunities(form) {
        const status = document.getElementById("opportunity-status");
        const results = document.getElementById("opportunity-results");
        const button = form.querySelector("button[type=submit]");
        const query = form.elements.query.value.trim();
        button.disabled = true;
        status.textContent = "Searching current remote listings…";
        results.innerHTML = "";
        try {
            const response = await window.ScholarAIAPI.discoverOpportunities(query, 20);
            const opportunities = response.opportunities || [];
            status.textContent = `Found ${opportunities.length} listings${response.providers_failed?.length ? "; some sources were unavailable" : ""}.`;
            results.innerHTML = opportunities.map(item => {
                const opportunity = item.opportunity || item;
                const url = opportunity.application_url || opportunity.official_url || opportunity.source_url;
                if (!url) return "";
                return `<article class="resource-card">
                    <p class="resource-meta">${html(opportunity.opportunity_type || "Remote role")}${opportunity.location ? ` · ${html(opportunity.location)}` : " · Remote"}</p>
                    <h3><a href="${html(url)}" target="_blank" rel="noopener noreferrer">${html(opportunity.title)}</a></h3>
                    <p>${html(opportunity.description || "Open the original listing for role details.").slice(0, 700)}</p>
                    ${opportunity.organizer ? `<span>${html(opportunity.organizer)}</span>` : ""}
                </article>`;
            }).join("") || "<p>No current listings matched. Try another role or skill.</p>";
        } catch (error) {
            status.textContent = error.message || "Opportunity search failed. Please try again.";
        } finally {
            button.disabled = false;
        }
    }

    document.addEventListener("click", async event => {
        const button = event.target.closest("[data-recommendation-feedback]");
        if (!button) return;
        button.disabled = true;
        try {
            await window.ScholarAIAPI.submitRecommendationFeedback(
                button.dataset.recommendationId,
                button.dataset.recommendationFeedback,
            );
            button.closest(".resource-feedback").textContent = "Thanks for your feedback.";
        } catch (error) {
            button.disabled = false;
            const status = document.getElementById("recommendation-status");
            if (status) status.textContent = error.message || "Feedback could not be saved.";
        }
    });

    document.addEventListener("submit", event => {
        if (event.target.id === "document-upload-form") {
            event.preventDefault(); void submitUpload(event.target);
        } else if (event.target.id === "document-question-form") {
            event.preventDefault(); void submitDocumentQuestion(event.target);
        } else if (event.target.id === "recommendation-form") {
            event.preventDefault(); void submitRecommendations(event.target);
        } else if (event.target.id === "opportunity-form") {
            event.preventDefault(); void submitOpportunities(event.target);
        }
    });

    document.addEventListener("keydown", event => {
        if (
            event.target.id === "document-question" &&
            event.key === "Enter" &&
            !event.shiftKey &&
            !event.isComposing
        ) {
            event.preventDefault();
            event.target.form?.requestSubmit();
        }
    });

    window.ScholarAIFeatures = Object.freeze({
        render: name => name === "My Documents" ? renderDocuments()
            : name === "Learning Resources" ? renderRecommendations("Learning Resources")
                : name === "Recommendations" ? renderRecommendations()
                    : name === "Opportunities" ? renderOpportunities() : null,
    });
})();

