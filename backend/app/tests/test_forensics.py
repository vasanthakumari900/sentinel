import numpy as np
import cv2
from app.services.ai.document_preprocessor import preprocessor
from app.services.ai.image_forensics import forensic_engine
from app.services.storage.storage_service import storage_service


def test_blur_and_quality_assessment():
    # Create sharp synthetic image with high contrast text
    sharp_img = np.ones((200, 400, 3), dtype=np.uint8) * 255
    cv2.putText(sharp_img, "OFFICIAL IDENTITY", (20, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3)

    metrics = preprocessor.analyze_quality(sharp_img)
    assert "laplacian_blur_score" in metrics
    assert "is_blurry" in metrics
    assert metrics["laplacian_blur_score"] > 50.0  # Sharp image should have significant variance


def test_ela_execution_and_heatmap_generation():
    # Create image with artificial spliced rectangle
    img = np.ones((256, 256, 3), dtype=np.uint8) * 120
    # Add high frequency spliced block
    img[50:120, 50:120] = np.random.randint(0, 255, (70, 70, 3), dtype=np.uint8)

    ela_score, status, heatmap_path = forensic_engine.run_ela(img, case_id="TEST_CASE")
    try:
        assert isinstance(ela_score, float)
        assert ela_score >= 0.0
        assert heatmap_path.endswith(".png")
    finally:
        storage_service.delete_managed_file(heatmap_path)
