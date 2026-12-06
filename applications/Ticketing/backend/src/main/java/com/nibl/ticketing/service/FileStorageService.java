package com.nibl.ticketing.service;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.Resource;
import org.springframework.core.io.UrlResource;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.util.StringUtils;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.net.MalformedURLException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.util.Locale;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;

@Service
public class FileStorageService {

    /** File types accepted as ticket attachments (no scripts, pages, programs or archives). */
    private static final Set<String> ALLOWED_EXTENSIONS = Set.of(
            "pdf", "png", "jpg", "jpeg", "gif", "bmp", "txt", "csv", "log",
            "doc", "docx", "xls", "xlsx", "ppt", "pptx");

    private final Path fileStorageLocation;

    public FileStorageService(@Value("${app.upload-dir:../data/tickets}") String uploadDir) {
        this.fileStorageLocation = Paths.get(uploadDir).toAbsolutePath().normalize();
        try {
            Files.createDirectories(this.fileStorageLocation);
        } catch (IOException ex) {
            throw new RuntimeException("Could not create the upload directory.", ex);
        }
    }

    public String storeFile(MultipartFile file) {
        if (file == null || file.isEmpty()) {
            return null;
        }

        // Keep only the file's own name (no folders), a safe character set and a sane length.
        String rawName = StringUtils.cleanPath(Objects.requireNonNull(file.getOriginalFilename()));
        rawName = rawName.substring(Math.max(rawName.lastIndexOf('/'), rawName.lastIndexOf('\\')) + 1);
        int dot = rawName.lastIndexOf('.');
        String ext = dot < 0 ? "" : rawName.substring(dot + 1).toLowerCase(Locale.ROOT);
        if (!ALLOWED_EXTENSIONS.contains(ext)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "This file type is not allowed. Use PDF, image, text, Word, Excel or PowerPoint files.");
        }
        String baseName = (dot < 0 ? rawName : rawName.substring(0, dot)).replaceAll("[^A-Za-z0-9._-]+", "_").replaceAll("\\.{2,}", ".");
        if (baseName.length() > 80) baseName = baseName.substring(0, 80);
        if (baseName.isBlank()) baseName = "file";
        String originalFilename = baseName + "." + ext;
        // A UUID in front prevents duplicate-name collisions
        String uniqueFilename = UUID.randomUUID() + "_" + originalFilename;

        try {
            if (uniqueFilename.contains("..")) {
                throw new RuntimeException("Filename contains invalid path sequence: " + uniqueFilename);
            }

            Path targetLocation = this.fileStorageLocation.resolve(uniqueFilename);
            Files.copy(file.getInputStream(), targetLocation, StandardCopyOption.REPLACE_EXISTING);

            return uniqueFilename;
        } catch (IOException ex) {
            throw new RuntimeException("Could not store file " + uniqueFilename, ex);
        }
    }

    /** Removes a stored attachment (quietly does nothing if it is missing or outside the folder). */
    public void deleteFile(String fileName) {
        if (fileName == null || fileName.isBlank()) return;
        try {
            Path filePath = this.fileStorageLocation.resolve(fileName).normalize();
            if (filePath.startsWith(this.fileStorageLocation)) Files.deleteIfExists(filePath);
        } catch (IOException | RuntimeException ignored) {
            // the ticket is already deleted; a leftover file is harmless
        }
    }

    public Resource loadFileAsResource(String fileName) {
        try {
            Path filePath = this.fileStorageLocation.resolve(fileName).normalize();
            if (!filePath.startsWith(this.fileStorageLocation)) {          // no ../ outside the upload folder
                throw new RuntimeException("File not found: " + fileName);
            }
            Resource resource = new UrlResource(filePath.toUri());
            if (resource.exists()) {
                return resource;
            } else {
                throw new RuntimeException("File not found: " + fileName);
            }
        } catch (MalformedURLException ex) {
            throw new RuntimeException("File not found: " + fileName, ex);
        }
    }
}