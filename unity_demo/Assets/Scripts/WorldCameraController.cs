using UnityEngine;

/// <summary>
/// Desktop preview controls for the world-space panel.
/// Hold the right mouse button and drag to orbit; use the wheel to zoom.
/// </summary>
public sealed class WorldCameraController : MonoBehaviour
{
    [SerializeField] private float orbitSpeed = 3.2f;
    [SerializeField] private float zoomSpeed = 1.8f;
    [SerializeField] private float minimumDistance = 1.7f;
    [SerializeField] private float maximumDistance = 7f;
    [SerializeField] private float minimumPitch = -25f;
    [SerializeField] private float maximumPitch = 55f;

    private Vector3 focusPoint;
    private float distance = 3.1f;
    private float yaw;
    private float pitch = 2f;
    private bool configured;

    public void Configure(Vector3 target)
    {
        focusPoint = target;
        Vector3 offset = transform.position - focusPoint;
        distance = Mathf.Clamp(offset.magnitude, minimumDistance, maximumDistance);
        if (offset.sqrMagnitude > .001f)
        {
            Quaternion look = Quaternion.LookRotation(-offset.normalized, Vector3.up);
            yaw = look.eulerAngles.y;
            pitch = NormalizeAngle(look.eulerAngles.x);
        }
        configured = true;
        ApplyTransform();
    }

    private void Update()
    {
        if (!configured) return;

        if (Input.GetMouseButton(1))
        {
            yaw += Input.GetAxis("Mouse X") * orbitSpeed;
            pitch -= Input.GetAxis("Mouse Y") * orbitSpeed;
            pitch = Mathf.Clamp(pitch, minimumPitch, maximumPitch);
        }

        float wheel = Input.GetAxis("Mouse ScrollWheel");
        if (Mathf.Abs(wheel) > .0001f)
            distance = Mathf.Clamp(distance - wheel * zoomSpeed, minimumDistance, maximumDistance);

        ApplyTransform();
    }

    private void ApplyTransform()
    {
        Quaternion orbit = Quaternion.Euler(pitch, yaw, 0f);
        transform.position = focusPoint + orbit * (Vector3.back * distance);
        transform.rotation = Quaternion.LookRotation(focusPoint - transform.position, Vector3.up);
    }

    private static float NormalizeAngle(float value)
    {
        return value > 180f ? value - 360f : value;
    }
}
