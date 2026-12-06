package com.nibl.ticketing.controller;

import com.nibl.ticketing.entity.Ticket;
import com.nibl.ticketing.enums.Priority;
import com.nibl.ticketing.enums.TicketStatus;
import com.nibl.ticketing.service.FileStorageService;
import com.nibl.ticketing.service.TicketService;

import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.core.io.Resource;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.util.List;

@RestController
@RequestMapping("/api/tickets")
@RequiredArgsConstructor
public class TicketController {

    private final TicketService ticketService;
    private final FileStorageService fileStorageService;

    @GetMapping("/my")
    public List<Ticket> getMyTickets() {
        return ticketService.getMyTickets();
    }

    @GetMapping
    @PreAuthorize("hasAnyRole('ADMIN','IT_ENGINEER')")
    public List<Ticket> getAllTickets() {

        return ticketService.getAllTickets();
    }

    @PutMapping("/{id}/assign/{engineerId}")
    @PreAuthorize("hasRole('ADMIN')")
    public Ticket assignTicket(
            @PathVariable Long id,
            @PathVariable Long engineerId) {

        return ticketService.assignTicket(
                id,
                engineerId);
    }

    @PutMapping("/{id}/status")
    @PreAuthorize("hasRole('IT_ENGINEER')")
    public Ticket updateStatus(
            @PathVariable Long id,
            @RequestParam TicketStatus status) {
        return ticketService.updateStatus(id, status);
    }
    @DeleteMapping("/{id}")
    @PreAuthorize("hasRole('ADMIN')")
    public void deleteTicket(@PathVariable Long id) {
        ticketService.deleteTicket(id);
    }

    @GetMapping("/assigned")
    @PreAuthorize("hasRole('IT_ENGINEER')")
    public List<Ticket> getAssignedTickets() {
        return ticketService.getAssignedTickets();
    }

    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<Ticket> createTicket(
            @RequestParam("title") String title,
            @RequestParam("description") String description,
            @RequestParam("priority") Priority priority,
            @RequestParam(value = "file", required = false) MultipartFile file
    ) {
        title = clean(title);
        description = clean(description);
        if (title.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Title is required.");
        }
        if (title.length() > 200) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Title is too long (max 200 characters).");
        }
        if (description.length() > 2000) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Description is too long (max 2000 characters).");
        }
        Ticket ticket = new Ticket();
        ticket.setTitle(title);
        ticket.setDescription(description);
        ticket.setPriority(priority);

        Ticket createdTicket = ticketService.createTicket(ticket, file);
        return ResponseEntity.ok(createdTicket);
    }

    /** Trim, and drop control characters (a NUL byte makes PostgreSQL fail). Line breaks and tabs are kept. */
    private static String clean(String value) {
        return value == null ? "" : value.replaceAll("[\\x00-\\x08\\x0B\\x0C\\x0E-\\x1F\\x7F]", "").trim();
    }

    /** Only these types may open inside the browser; everything else is always downloaded. */
    private static final java.util.Map<String, String> INLINE_TYPES = java.util.Map.of(
            "pdf", "application/pdf",
            "png", "image/png",
            "jpg", "image/jpeg",
            "jpeg", "image/jpeg");

    @GetMapping("/attachments/{fileName:.+}")
    public ResponseEntity<Resource> getAttachment(@PathVariable String fileName, HttpServletRequest request) {
        ticketService.checkAttachmentAccess(fileName);
        Resource resource = fileStorageService.loadFileAsResource(fileName);

        String name = resource.getFilename() == null ? fileName : resource.getFilename();
        int dot = name.lastIndexOf('.');
        String ext = dot < 0 ? "" : name.substring(dot + 1).toLowerCase(java.util.Locale.ROOT);
        String inlineType = INLINE_TYPES.get(ext);

        // Safe types (PDF / PNG / JPG) open in the browser; anything else (old .html uploads, etc.) is forced to
        // download as plain bytes, so a stored page can never run in the portal's origin.
        ResponseEntity.BodyBuilder reply = ResponseEntity.ok()
                .contentType(MediaType.parseMediaType(inlineType != null ? inlineType : "application/octet-stream"))
                .header(HttpHeaders.CONTENT_DISPOSITION,
                        ContentDisposition.builder(inlineType != null ? "inline" : "attachment")
                                .filename(name).build().toString())
                .header("X-Content-Type-Options", "nosniff");
        if (inlineType == null) {
            reply.header("Content-Security-Policy", "default-src 'none'; sandbox");
        }
        return reply.body(resource);
    }
}
