"use strict";

/** Same-origin API client with authenticated session refresh. */
(function () {
    const API_BASE_URL = "";
    const ACCESS_TOKEN_KEY = "scholarai-access-token";
    const REFRESH_TOKEN_KEY = "scholarai-refresh-token";
    const REQUEST_TIMEOUT_MS = 660000;

    function clearTokens() {
        sessionStorage.removeItem(ACCESS_TOKEN_KEY);
        sessionStorage.removeItem(REFRESH_TOKEN_KEY);
    }

    function storeTokens(data) {
        if (!data?.access_token || !data?.refresh_token) {
            throw new Error("The authentication response did not include session tokens.");
        }
        sessionStorage.setItem(ACCESS_TOKEN_KEY, data.access_token);
        sessionStorage.setItem(REFRESH_TOKEN_KEY, data.refresh_token);
    }

    async function parseResponse(response) {
        const contentType = response.headers.get("content-type") || "";
        const data = contentType.includes("application/json")
            ? await response.json()
            : null;

        if (!response.ok) {
            let message = `Request failed (${response.status}).`;
            if (Array.isArray(data?.detail)) {
                message = data.detail.map(item => item.msg || "Invalid request.").join(" ");
            } else if (typeof data?.detail === "string") {
                message = data.detail;
            }
            const error = new Error(message);
            error.status = response.status;
            throw error;
        }
        return data;
    }

    async function rawRequest(endpoint, options = {}, withAuth = true) {
        const controller = new AbortController();
        const timeoutId = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
        const isFormData = options.body instanceof FormData;
        const headers = {
            Accept: "application/json",
            ...(options.body && !isFormData ? { "Content-Type": "application/json" } : {}),
            ...options.headers,
        };
        const token = withAuth && sessionStorage.getItem(ACCESS_TOKEN_KEY);
        if (token) headers.Authorization = `Bearer ${token}`;

        try {
            const response = await fetch(`${API_BASE_URL}${endpoint}`, {
                ...options,
                headers,
                signal: controller.signal,
            });
            return await parseResponse(response);
        } catch (error) {
            if (error.name === "AbortError") {
                throw new Error("The request took too long. Please try again.");
            }
            if (error instanceof TypeError) {
                throw new Error("Unable to connect to ScholarAI. Please check your connection.");
            }
            throw error;
        } finally {
            window.clearTimeout(timeoutId);
        }
    }

    let refreshInProgress = null;
    async function refreshSession() {
        if (refreshInProgress) return refreshInProgress;
        const refreshToken = sessionStorage.getItem(REFRESH_TOKEN_KEY);
        if (!refreshToken) throw new Error("Please sign in to continue.");

        refreshInProgress = rawRequest(
            "/api/v1/auth/refresh",
            { method: "POST", body: JSON.stringify({ refresh_token: refreshToken }) },
            false
        ).then(data => {
            storeTokens(data);
            return data;
        }).catch(error => {
            if (error.status === 401) {
                clearTokens();
                window.dispatchEvent(new CustomEvent("scholarai:unauthorized"));
            }
            throw error;
        }).finally(() => {
            refreshInProgress = null;
        });
        return refreshInProgress;
    }

    async function request(endpoint, options = {}) {
        try {
            return await rawRequest(endpoint, options);
        } catch (error) {
            const isAuthRequest = endpoint.endsWith("/auth/login") ||
                endpoint.endsWith("/auth/register") ||
                endpoint.endsWith("/auth/refresh");
            if (error.status !== 401 || isAuthRequest) throw error;
            if (!sessionStorage.getItem(REFRESH_TOKEN_KEY)) {
                clearTokens();
                window.dispatchEvent(new CustomEvent("scholarai:unauthorized"));
                throw error;
            }
            await refreshSession();
            try {
                return await rawRequest(endpoint, options);
            } catch (retryError) {
                if (retryError.status === 401) {
                    clearTokens();
                    window.dispatchEvent(new CustomEvent("scholarai:unauthorized"));
                }
                throw retryError;
            }
        }
    }

    async function login(email, password) {
        const data = await rawRequest("/api/v1/auth/login", {
            method: "POST",
            body: JSON.stringify({ email, password }),
        }, false);
        storeTokens(data);
        return data.user;
    }

    async function register(fullName, email, password) {
        return rawRequest("/api/v1/auth/register", {
            method: "POST",
            body: JSON.stringify({ full_name: fullName, email, password }),
        }, false);
    }

    async function currentUser() {
        return request("/api/v1/auth/me");
    }

    async function restoreSession() {
        if (!sessionStorage.getItem(REFRESH_TOKEN_KEY)) return null;
        try {
            if (!sessionStorage.getItem(ACCESS_TOKEN_KEY)) await refreshSession();
            return await currentUser();
        } catch (error) {
            if (error.status === 401) clearTokens();
            return null;
        }
    }

    async function logout() {
        try {
            if (sessionStorage.getItem(ACCESS_TOKEN_KEY)) {
                await request("/api/v1/sessions", { method: "DELETE" });
            }
        } finally {
            clearTokens();
        }
    }

    async function sendChatMessage(message, conversationId = null) {
        const trimmedMessage = String(message || "").trim();
        if (!trimmedMessage) throw new Error("Please enter a message before sending.");
        if (trimmedMessage.length > 5000) {
            throw new Error("Your message must contain no more than 5000 characters.");
        }

        const serverConversationId = conversationId && !conversationId.startsWith("local-")
            ? conversationId
            : null;
        const data = await request("/api/v1/chat", {
            method: "POST",
            body: JSON.stringify({ message: trimmedMessage, conversation_id: serverConversationId }),
        });
        if (data?.status !== "success" || typeof data.answer !== "string" || !data.answer.trim()) {
            throw new Error("ScholarAI received an unexpected response from the backend.");
        }
        return data;
    }

    async function listConversations() {
        return request("/api/v1/conversations");
    }

    async function getConversation(id) {
        return request(`/api/v1/conversations/${encodeURIComponent(id)}`);
    }

    async function renameConversation(id, title) {
        return request(`/api/v1/conversations/${encodeURIComponent(id)}`, {
            method: "PATCH",
            body: JSON.stringify({ title }),
        });
    }

    async function deleteConversation(id) {
        return request(`/api/v1/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });
    }

    async function clearConversation(id) {
        return request(`/api/v1/conversations/${encodeURIComponent(id)}/messages`, { method: "DELETE" });
    }

    async function checkHealth() {
        return request("/health", {}, false);
    }

    async function uploadDocument(file) {
        const body = new FormData();
        body.append("file", file);
        return request("/api/v1/documents", { method: "POST", body });
    }

    async function listDocuments() {
        return request("/api/v1/documents?limit=100");
    }

    async function getDocumentStatus(id) {
        return request(`/api/v1/documents/${encodeURIComponent(id)}/status`);
    }

    async function askDocuments(query, documentId = null) {
        return request("/api/v1/rag/ask", {
            method: "POST",
            body: JSON.stringify({ query, document_id: documentId || null, limit: 8 }),
        });
    }

    async function discoverResources(query, limit = 10) {
        return request("/api/v1/resources/recommendations", {
            method: "POST",
            body: JSON.stringify({ query, limit_per_provider: Math.min(50, Math.max(1, limit)) }),
        });
    }

    async function discoverOpportunities(query, limit = 20) {
        return request("/api/v1/opportunities/discover", {
            method: "POST",
            body: JSON.stringify({
                query,
                is_remote: true,
                limit_per_provider: Math.min(50, Math.max(1, limit)),
                max_results: Math.min(100, Math.max(1, limit)),
                ranking_limit: Math.min(100, Math.max(1, limit)),
            }),
        });
    }

    async function generateRecommendations(payload) {
        return request("/api/v1/recommendations/generate", {
            method: "POST",
            body: JSON.stringify(payload),
        });
    }

    async function submitRecommendationFeedback(id, feedbackType) {
        return request(`/api/v1/recommendations/${encodeURIComponent(id)}/feedback`, {
            method: "POST",
            body: JSON.stringify({ feedback_type: feedbackType }),
        });
    }

    async function recordLearningActivity(payload) {
        return request("/api/v1/learning-activities/", {
            method: "POST",
            body: JSON.stringify(payload),
        });
    }

    window.ScholarAIAPI = Object.freeze({
        login,
        register,
        currentUser,
        restoreSession,
        logout,
        sendChatMessage,
        listConversations,
        getConversation,
        renameConversation,
        deleteConversation,
        clearConversation,
        checkHealth,
        uploadDocument,
        listDocuments,
        getDocumentStatus,
        askDocuments,
        discoverResources,
        discoverOpportunities,
        generateRecommendations,
        submitRecommendationFeedback,
        recordLearningActivity,
    });
})();

