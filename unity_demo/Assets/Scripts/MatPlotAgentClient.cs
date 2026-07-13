using System;
using System.Collections;
using System.IO;
using System.Globalization;
using System.Text.RegularExpressions;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.UI;

public class MatPlotAgentClient : MonoBehaviour
{
    [Header("Backend")]
    [SerializeField] private string backendUrl = "http://127.0.0.1:8000";
    [SerializeField] private float pollIntervalSeconds = 1.5f;
    [SerializeField] private int requestTimeoutSeconds = 30;

    [Header("Input")]
    [SerializeField] private InputField promptInput;
    [SerializeField] private InputField dataPathInput;
    [SerializeField] private Button generateButton;
    [SerializeField] private Button resetButton;

    [Header("Output")]
    [SerializeField] private Text statusText;
    [SerializeField] private Text progressText;
    [SerializeField] private Slider progressSlider;
    [SerializeField] private Text comparisonText;
    [SerializeField] private Text errorText;
    [SerializeField] private InputField codeOutput;
    [SerializeField] private InputField logOutput;
    [SerializeField] private RawImage plotImage;

    private string currentJobId;
    private Coroutine activeRequest;
    private Texture2D currentTexture;

    [Serializable] private class HealthResponse { public string status; public string service; }
    [Serializable] private class CreateJobResponse { public string job_id; public string status; public string status_url; }
    [Serializable] private class JobStatus
    {
        public string job_id;
        public string status;
        public string stage;
        public float progress;
        public string comparison_status;
        public bool review_skipped;
        public bool rollback_used;
        public string error;
        public string image_url;
        public string code_url;
        public string log_url;
        public string result_url;
    }

    public void Configure(
        InputField prompt, InputField dataPath, Button generate, Button reset,
        Text status, Text progress, Slider slider, Text comparison,
        Text error, InputField code, InputField log, RawImage image)
    {
        promptInput = prompt; dataPathInput = dataPath; generateButton = generate;
        resetButton = reset; statusText = status; progressText = progress;
        progressSlider = slider; comparisonText = comparison; errorText = error;
        codeOutput = code; logOutput = log; plotImage = image;
    }

    private void Start() { CheckHealth(); }

    public void CheckHealth()
    {
        if (activeRequest == null) activeRequest = StartCoroutine(CheckHealthRoutine());
    }

    public void Generate()
    {
        if (activeRequest != null) return;
        string path = dataPathInput != null ? dataPathInput.text.Trim() : "";
        string prompt = promptInput != null ? promptInput.text.Trim() : "";
        if (prompt.Length == 0) { ShowError("Please enter a plotting prompt."); return; }
        if (!File.Exists(path)) { ShowError("Data file does not exist: " + path); return; }
        activeRequest = StartCoroutine(CreateAndMonitorJob(prompt, path));
    }

    public void ResetDemo()
    {
        if (activeRequest != null) StopCoroutine(activeRequest);
        activeRequest = null;
        currentJobId = null;
        SetBusy(false);
        ReplaceTexture(null);
        if (statusText) statusText.text = "Ready";
        if (progressText) progressText.text = "0%";
        if (progressSlider) progressSlider.value = 0;
        if (comparisonText) comparisonText.text = "";
        if (errorText) errorText.text = "";
        if (codeOutput) codeOutput.text = "";
        if (logOutput) logOutput.text = "";
    }

    public void ShowInitialImage() { if (!string.IsNullOrEmpty(currentJobId)) StartCoroutine(DownloadImage($"/jobs/{currentJobId}/initial-image")); }
    public void ShowCandidateImage() { if (!string.IsNullOrEmpty(currentJobId)) StartCoroutine(DownloadImage($"/jobs/{currentJobId}/candidate-image")); }
    public void ShowFinalImage() { if (!string.IsNullOrEmpty(currentJobId)) StartCoroutine(DownloadImage($"/jobs/{currentJobId}/image")); }

    private IEnumerator CheckHealthRoutine()
    {
        using (UnityWebRequest request = UnityWebRequest.Get(Api("/health")))
        {
            request.timeout = requestTimeoutSeconds;
            yield return request.SendWebRequest();
            if (request.result != UnityWebRequest.Result.Success) ShowError("后端不可用：" + RequestError(request));
            else
            {
                HealthResponse response = ParseHealth(request.downloadHandler.text);
                if (statusText) statusText.text = response != null ? $"{response.service}: {response.status}" : "Invalid health response";
            }
        }
        activeRequest = null;
    }

    private IEnumerator CreateAndMonitorJob(string prompt, string filePath)
    {
        SetBusy(true); ShowError("");
        byte[] bytes;
        try { bytes = File.ReadAllBytes(filePath); }
        catch (Exception ex) { Fail("读取数据文件失败：" + ex.Message); yield break; }

        WWWForm form = new WWWForm();
        form.AddField("prompt", prompt);
        form.AddBinaryData("data", bytes, Path.GetFileName(filePath), "application/octet-stream");
        using (UnityWebRequest request = UnityWebRequest.Post(Api("/jobs"), form))
        {
            request.timeout = requestTimeoutSeconds;
            yield return request.SendWebRequest();
            if (request.result != UnityWebRequest.Result.Success) { Fail("创建任务失败：" + RequestError(request)); yield break; }
            CreateJobResponse response = ParseCreateJob(request.downloadHandler.text);
            if (response == null || string.IsNullOrEmpty(response.job_id)) { Fail("无法解析任务响应。"); yield break; }
            currentJobId = response.job_id;
        }

        while (true)
        {
            using (UnityWebRequest request = UnityWebRequest.Get(Api($"/jobs/{currentJobId}")))
            {
                request.timeout = requestTimeoutSeconds;
                yield return request.SendWebRequest();
                if (request.result != UnityWebRequest.Result.Success) { Fail("查询任务失败：" + RequestError(request)); yield break; }
                JobStatus job = ParseJobStatus(request.downloadHandler.text);
                if (job == null) { Fail("无法解析任务状态。"); yield break; }
                UpdateStatus(job);
                if (job.status == "failed") { Fail(job.error ?? "任务失败"); yield break; }
                if (job.status == "completed")
                {
                    yield return DownloadImage(job.image_url);
                    yield return DownloadText(job.code_url, value => { if (codeOutput) codeOutput.text = value; });
                    yield return DownloadText(job.log_url, value => { if (logOutput) logOutput.text = value; });
                    SetBusy(false); activeRequest = null; yield break;
                }
            }
            yield return new WaitForSeconds(pollIntervalSeconds);
        }
    }

    private IEnumerator DownloadImage(string relativeUrl)
    {
        using (UnityWebRequest request = UnityWebRequestTexture.GetTexture(Api(relativeUrl)))
        {
            request.timeout = requestTimeoutSeconds;
            yield return request.SendWebRequest();
            if (request.result != UnityWebRequest.Result.Success) { ShowError("图片下载失败：" + RequestError(request)); yield break; }
            ReplaceTexture(DownloadHandlerTexture.GetContent(request));
        }
    }

    private IEnumerator DownloadText(string relativeUrl, Action<string> apply)
    {
        using (UnityWebRequest request = UnityWebRequest.Get(Api(relativeUrl)))
        {
            request.timeout = requestTimeoutSeconds;
            yield return request.SendWebRequest();
            apply(request.result == UnityWebRequest.Result.Success ? request.downloadHandler.text : "下载失败：" + RequestError(request));
        }
    }

    private void UpdateStatus(JobStatus job)
    {
        if (statusText) statusText.text = $"{job.status} / {job.stage}";
        if (progressSlider) progressSlider.value = Mathf.Clamp01(job.progress);
        if (progressText) progressText.text = $"{Mathf.RoundToInt(job.progress * 100)}%";
        if (comparisonText) comparisonText.text = $"comparison: {job.comparison_status}\nreview skipped: {job.review_skipped}\nrollback: {job.rollback_used}";
    }

    private HealthResponse ParseHealth(string json)
    {
        try { return new HealthResponse { status = JsonString(json, "status"), service = JsonString(json, "service") }; }
        catch (Exception ex) { ShowError("JSON 解析失败：" + ex.Message); return null; }
    }

    private CreateJobResponse ParseCreateJob(string json)
    {
        try { return new CreateJobResponse { job_id = JsonString(json, "job_id"), status = JsonString(json, "status"), status_url = JsonString(json, "status_url") }; }
        catch (Exception ex) { ShowError("JSON 解析失败：" + ex.Message); return null; }
    }

    private JobStatus ParseJobStatus(string json)
    {
        try
        {
            return new JobStatus {
                job_id = JsonString(json, "job_id"), status = JsonString(json, "status"),
                stage = JsonString(json, "stage"), progress = JsonFloat(json, "progress"),
                comparison_status = JsonString(json, "comparison_status"),
                review_skipped = JsonBool(json, "review_skipped"), rollback_used = JsonBool(json, "rollback_used"),
                error = JsonString(json, "error"), image_url = JsonString(json, "image_url"),
                code_url = JsonString(json, "code_url"), log_url = JsonString(json, "log_url"),
                result_url = JsonString(json, "result_url")
            };
        }
        catch (Exception ex) { ShowError("JSON 解析失败：" + ex.Message); return null; }
    }

    private static string JsonString(string json, string key)
    {
        Match match = Regex.Match(json, "\\\"" + Regex.Escape(key) + "\\\"\\s*:\\s*(null|\\\"((?:\\\\.|[^\\\"])*)\\\")");
        if (!match.Success || match.Groups[1].Value == "null") return null;
        return Regex.Unescape(match.Groups[2].Value);
    }

    private static bool JsonBool(string json, string key)
    {
        Match match = Regex.Match(json, "\\\"" + Regex.Escape(key) + "\\\"\\s*:\\s*(true|false)", RegexOptions.IgnoreCase);
        return match.Success && string.Equals(match.Groups[1].Value, "true", StringComparison.OrdinalIgnoreCase);
    }

    private static float JsonFloat(string json, string key)
    {
        Match match = Regex.Match(json, "\\\"" + Regex.Escape(key) + "\\\"\\s*:\\s*(-?[0-9]+(?:\\.[0-9]+)?)");
        return match.Success ? float.Parse(match.Groups[1].Value, CultureInfo.InvariantCulture) : 0f;
    }

    private string Api(string path) => backendUrl.TrimEnd('/') + "/" + (path ?? "").TrimStart('/');
    private string RequestError(UnityWebRequest request) => $"HTTP {request.responseCode}: {request.error}\n{request.downloadHandler?.text}";
    private void ShowError(string message) { if (errorText) errorText.text = message; }
    private void SetBusy(bool busy) { if (generateButton) generateButton.interactable = !busy; if (resetButton) resetButton.interactable = true; }
    private void Fail(string message) { ShowError(message); if (statusText) statusText.text = "Failed"; SetBusy(false); activeRequest = null; }

    private void ReplaceTexture(Texture2D texture)
    {
        if (plotImage) plotImage.texture = texture;
        if (currentTexture != null) Destroy(currentTexture);
        currentTexture = texture;
    }

    private void OnDestroy() { if (currentTexture != null) Destroy(currentTexture); }
}
