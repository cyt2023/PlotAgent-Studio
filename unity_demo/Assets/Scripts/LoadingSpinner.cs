using UnityEngine;

public class LoadingSpinner : MonoBehaviour
{
    [SerializeField] private float degreesPerSecond = 180f;
    private void Update() { transform.Rotate(0f, 0f, -degreesPerSecond * Time.unscaledDeltaTime); }
}
