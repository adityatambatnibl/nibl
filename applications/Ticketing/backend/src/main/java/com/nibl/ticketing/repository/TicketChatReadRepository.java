package com.nibl.ticketing.repository;

import com.nibl.ticketing.entity.TicketChatRead;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

import java.util.Optional;

@Repository
public interface TicketChatReadRepository extends JpaRepository<TicketChatRead, Long> {

    Optional<TicketChatRead> findByTicketIdAndUserId(Long ticketId, Long userId);

    @Transactional
    void deleteByTicketId(Long ticketId);

    @Transactional
    void deleteByUserId(Long userId);
}
