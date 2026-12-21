import { useEffect, useRef, useState } from "react";

export const MAX_IMAGES = 5;
const MAX_FILE_SIZE = 5 * 1024 * 1024;
const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

export function validateService(form) {
  if (!form.category_id) return "Please select a service category.";
  if (!form.service_name.trim()) return "Please enter a service name.";
  if (form.price === "" || Number(form.price) < 0) return "Please enter a valid service price.";
  return "";
}

export function useServiceForm() {
  const [formData, setFormData] = useState({
    category_id: "",
    service_name: "",
    description: "",
    price: "",
    included_details: "",
    excluded_details: "",
  });
  const [selectedFiles, setSelectedFiles] = useState([]);
  const previews = useRef(new Set());

  useEffect(() => {
    const urls = previews.current;
    return () => {
      for (const url of urls) URL.revokeObjectURL(url);
      urls.clear();
    };
  }, []);

  function handleChange(event) {
    const { name, value } = event.target;
    setFormData((previous) => ({ ...previous, [name]: value }));
  }

  function selectImages(input, existingCount = 0) {
    const files = Array.from(input.files || []);
    input.value = "";
    if (existingCount + selectedFiles.length + files.length > MAX_IMAGES) {
      return "A service can have a maximum of 5 portfolio images.";
    }
    for (const file of files) {
      if (!ALLOWED_TYPES.includes(file.type)) return "Only JPEG, PNG and WebP images are allowed.";
      if (file.size > MAX_FILE_SIZE) return `${file.name} exceeds the 5 MB file size limit.`;
    }

    const additions = files.map((file) => {
      const preview = URL.createObjectURL(file);
      previews.current.add(preview);
      return { file, preview };
    });
    setSelectedFiles((previous) => [...previous, ...additions]);
    return "";
  }

  function removeImage(index) {
    const { preview } = selectedFiles[index];
    URL.revokeObjectURL(preview);
    previews.current.delete(preview);
    setSelectedFiles((previous) => previous.filter((_, i) => i !== index));
  }

  return { formData, setFormData, handleChange, selectedFiles, selectImages, removeImage };
}
