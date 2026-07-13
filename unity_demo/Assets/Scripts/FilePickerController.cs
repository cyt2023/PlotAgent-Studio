using TMPro;
using UnityEngine;

public class FilePickerController : MonoBehaviour
{
    [SerializeField] private TMP_InputField dataPathInput;

    // No third-party picker is required. Paste or type an absolute path here.
    public void SetPath(string absolutePath)
    {
        if (dataPathInput != null) dataPathInput.text = absolutePath ?? string.Empty;
    }
}
