using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;

/// <summary>Builds a self-contained runtime UI without requiring TMP Essentials.</summary>
public sealed class DemoBootstrap : MonoBehaviour
{
    private static readonly Color Panel = new Color(.10f, .12f, .16f, 1f);
    private static readonly Color Field = new Color(.16f, .19f, .24f, 1f);
    private static readonly Color Accent = new Color(.16f, .55f, .95f, 1f);
    private static Font uiFont;

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    private static void Install()
    {
        if (FindObjectOfType<DemoBootstrap>() == null)
            new GameObject("MatPlotAgent Demo").AddComponent<DemoBootstrap>();
    }

    private void Awake()
    {
        if (FindObjectOfType<Canvas>() == null) Build();
    }

    private void Build()
    {
        uiFont = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
        if (FindObjectOfType<EventSystem>() == null)
            new GameObject("EventSystem", typeof(EventSystem), typeof(StandaloneInputModule)).transform.SetParent(transform);

        GameObject canvasGo = new GameObject("Canvas", typeof(Canvas), typeof(CanvasScaler), typeof(GraphicRaycaster));
        canvasGo.transform.SetParent(transform);
        canvasGo.GetComponent<Canvas>().renderMode = RenderMode.ScreenSpaceOverlay;
        CanvasScaler scaler = canvasGo.GetComponent<CanvasScaler>();
        scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
        scaler.referenceResolution = new Vector2(1600, 900);
        scaler.matchWidthOrHeight = .5f;
        RectTransform root = canvasGo.GetComponent<RectTransform>();

        Image left = Box("Controls", root, P(0, 0), P(.38f, 1), Panel);
        Image right = Box("Results", root, P(.38f, 0), Vector2.one, new Color(.055f, .065f, .085f));
        Label("Title", left.rectTransform, "MatPlotAgent-fixed", 30, TextAnchor.MiddleLeft, P(.04f, .91f), P(.96f, .98f));
        Label("Prompt label", left.rectTransform, "Plot prompt", 18, TextAnchor.MiddleLeft, P(.04f, .85f), P(.96f, .90f));
        InputField prompt = Input("Prompt", left.rectTransform, "Describe the chart you want...", true, P(.04f, .65f), P(.96f, .85f));
        Label("Path label", left.rectTransform, "Data file path (.csv / .json / .xlsx)", 18, TextAnchor.MiddleLeft, P(.04f, .59f), P(.96f, .64f));
        InputField path = Input("Data path", left.rectTransform, "C:\\data\\sample.csv", false, P(.04f, .52f), P(.96f, .59f));
        Button generate = Btn("Generate", left.rectTransform, "Generate", P(.04f, .44f), P(.48f, .50f), Accent);
        Button reset = Btn("Reset", left.rectTransform, "Reset", P(.52f, .44f), P(.96f, .50f), new Color(.35f, .38f, .44f));
        Text status = Label("Status", left.rectTransform, "Backend: checking...", 17, TextAnchor.MiddleLeft, P(.04f, .385f), P(.96f, .435f));
        Slider slider = Progress(left.rectTransform, P(.04f, .34f), P(.82f, .375f));
        Text progress = Label("Progress text", left.rectTransform, "0%", 16, TextAnchor.MiddleCenter, P(.83f, .33f), P(.96f, .38f));
        Text comparison = Label("Comparison", left.rectTransform, "comparison: -\nreview skipped: false\nrollback: false", 16, TextAnchor.UpperLeft, P(.04f, .22f), P(.96f, .33f));
        Text error = Label("Error", left.rectTransform, "", 16, TextAnchor.UpperLeft, P(.04f, .04f), P(.96f, .21f));
        error.color = new Color(1, .38f, .38f);

        RawImage plot = Plot(right.rectTransform, P(.02f, .36f), P(.98f, .98f));
        Button initial = Btn("Initial", right.rectTransform, "Initial", P(.02f, .30f), P(.17f, .35f), Field);
        Button candidate = Btn("Candidate", right.rectTransform, "Candidate", P(.18f, .30f), P(.35f, .35f), Field);
        Button final = Btn("Final", right.rectTransform, "Final", P(.36f, .30f), P(.51f, .35f), Accent);
        Label("Code label", right.rectTransform, "Final Python Code", 16, TextAnchor.MiddleLeft, P(.02f, .255f), P(.49f, .295f));
        Label("Log label", right.rectTransform, "Run Log", 16, TextAnchor.MiddleLeft, P(.51f, .255f), P(.98f, .295f));
        InputField code = Input("Code", right.rectTransform, "", true, P(.02f, .02f), P(.49f, .255f)); code.readOnly = true;
        InputField log = Input("Log", right.rectTransform, "", true, P(.51f, .02f), P(.98f, .255f)); log.readOnly = true;

        MatPlotAgentClient client = gameObject.AddComponent<MatPlotAgentClient>();
        client.Configure(prompt, path, generate, reset, status, progress, slider, comparison, error, code, log, plot);
        generate.onClick.AddListener(client.Generate); reset.onClick.AddListener(client.ResetDemo);
        initial.onClick.AddListener(client.ShowInitialImage); candidate.onClick.AddListener(client.ShowCandidateImage);
        final.onClick.AddListener(client.ShowFinalImage);
    }

    private static Vector2 P(float x, float y) { return new Vector2(x, y); }
    private static void Place(RectTransform rect, RectTransform parent, Vector2 min, Vector2 max, Vector2 inset)
    {
        rect.SetParent(parent, false); rect.anchorMin = min; rect.anchorMax = max;
        rect.offsetMin = inset; rect.offsetMax = -inset;
    }
    private static Image Box(string name, RectTransform parent, Vector2 min, Vector2 max, Color color)
    {
        GameObject go = new GameObject(name, typeof(RectTransform), typeof(Image));
        Place(go.GetComponent<RectTransform>(), parent, min, max, Vector2.zero);
        Image image = go.GetComponent<Image>(); image.color = color; return image;
    }
    private static Text Label(string name, RectTransform parent, string value, int size, TextAnchor align, Vector2 min, Vector2 max)
    {
        GameObject go = new GameObject(name, typeof(RectTransform), typeof(Text));
        Place(go.GetComponent<RectTransform>(), parent, min, max, new Vector2(6, 3));
        Text text = go.GetComponent<Text>(); text.text = value; text.font = uiFont; text.fontSize = size;
        text.alignment = align; text.color = Color.white; text.supportRichText = false; return text;
    }
    private static InputField Input(string name, RectTransform parent, string hint, bool multiline, Vector2 min, Vector2 max)
    {
        Image bg = Box(name, parent, min, max, Field);
        GameObject areaGo = new GameObject("Text Area", typeof(RectTransform), typeof(RectMask2D));
        RectTransform area = areaGo.GetComponent<RectTransform>(); Place(area, bg.rectTransform, Vector2.zero, Vector2.one, new Vector2(10, 6));
        Text value = Label("Text", area, "", 16, TextAnchor.UpperLeft, Vector2.zero, Vector2.one);
        Text placeholder = Label("Placeholder", area, hint, 16, TextAnchor.UpperLeft, Vector2.zero, Vector2.one);
        placeholder.color = new Color(1, 1, 1, .38f); placeholder.fontStyle = FontStyle.Italic;
        InputField input = bg.gameObject.AddComponent<InputField>(); input.textComponent = value; input.placeholder = placeholder;
        input.lineType = multiline ? InputField.LineType.MultiLineNewline : InputField.LineType.SingleLine; return input;
    }
    private static Button Btn(string name, RectTransform parent, string caption, Vector2 min, Vector2 max, Color color)
    {
        Image image = Box(name, parent, min, max, color); Button button = image.gameObject.AddComponent<Button>();
        button.targetGraphic = image; Label("Text", image.rectTransform, caption, 17, TextAnchor.MiddleCenter, Vector2.zero, Vector2.one); return button;
    }
    private static Slider Progress(RectTransform parent, Vector2 min, Vector2 max)
    {
        Image bg = Box("Progress", parent, min, max, Field); Image fill = Box("Fill", bg.rectTransform, Vector2.zero, Vector2.one, Accent);
        Slider slider = bg.gameObject.AddComponent<Slider>(); slider.fillRect = fill.rectTransform; slider.targetGraphic = fill;
        slider.interactable = false; slider.minValue = 0; slider.maxValue = 1; return slider;
    }
    private static RawImage Plot(RectTransform parent, Vector2 min, Vector2 max)
    {
        GameObject go = new GameObject("Plot", typeof(RectTransform), typeof(RawImage)); Place(go.GetComponent<RectTransform>(), parent, min, max, new Vector2(8, 8));
        RawImage raw = go.GetComponent<RawImage>(); raw.color = new Color(.96f, .96f, .96f); return raw;
    }
}
