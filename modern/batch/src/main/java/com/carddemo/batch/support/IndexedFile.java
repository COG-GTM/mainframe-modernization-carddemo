package com.carddemo.batch.support;

import java.io.BufferedReader;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Collection;
import java.util.Collections;
import java.util.Optional;
import java.util.TreeMap;
import java.util.function.Function;

/**
 * A VSAM KSDS emulated over a line-per-record fixed-width file: records are held in key order in
 * memory and written back, in key order, on {@link #close()} when the file was opened for update or
 * output. Keys are the raw key bytes, so ordering is byte (ASCII) order.
 *
 * @param <R> record type
 */
public final class IndexedFile<R> implements AutoCloseable {

    private final TreeMap<String, R> records = new TreeMap<>();
    private final Function<R, String> keyOf;
    private final Function<R, String> formatter;
    private final Path path;
    private final String ddName;
    private final boolean writable;

    private IndexedFile(Path path, String ddName, Function<R, String> keyOf, Function<R, String> formatter,
                        boolean writable) {
        this.path = path;
        this.ddName = ddName;
        this.keyOf = keyOf;
        this.formatter = formatter;
        this.writable = writable;
    }

    /** {@code OPEN INPUT} ({@code update == false}) or {@code OPEN I-O} ({@code update == true}). */
    public static <R> IndexedFile<R> open(Path path, String ddName, int recordLength, Function<String, R> parser,
                                          Function<R, String> keyOf, Function<R, String> formatter,
                                          boolean update, String openError) {
        if (update && Files.exists(path) && !Files.isWritable(path)) {
            throw Abend.fileStatus(openError, "37");
        }
        IndexedFile<R> file = new IndexedFile<>(path, ddName, keyOf, formatter, update);
        try (BufferedReader reader = Files.newBufferedReader(path, StandardCharsets.ISO_8859_1)) {
            String line;
            while ((line = reader.readLine()) != null) {
                if (!line.isBlank()) {
                    R record = parser.apply(FixedWidth.pad(line, recordLength));
                    if (file.records.putIfAbsent(keyOf.apply(record), record) != null) {
                        throw Abend.fileStatus(openError, "22");
                    }
                }
            }
        } catch (IOException e) {
            throw Abend.fileStatus(openError, "35");
        }
        return file;
    }

    /** {@code OPEN OUTPUT}: starts empty and replaces the file on close. */
    public static <R> IndexedFile<R> create(Path path, String ddName, Function<R, String> keyOf,
                                            Function<R, String> formatter, String openError) {
        boolean writable = Files.exists(path) ? Files.isWritable(path)
                : Files.isDirectory(path.toAbsolutePath().getParent())
                        && Files.isWritable(path.toAbsolutePath().getParent());
        if (!writable) {
            throw Abend.fileStatus(openError, "37");
        }
        return new IndexedFile<>(path, ddName, keyOf, formatter, true);
    }

    /** Random {@code READ}; empty when the key is not found (file status 23). */
    public Optional<R> read(String key) {
        return Optional.ofNullable(records.get(key));
    }

    /** {@code WRITE}; returns {@code false} on a duplicate key (file status 22). */
    public boolean write(R record) {
        return records.putIfAbsent(keyOf.apply(record), record) == null;
    }

    /** {@code REWRITE}; returns {@code false} when the key does not exist (file status 23). */
    public boolean rewrite(R record) {
        return records.replace(keyOf.apply(record), record) != null;
    }

    /** All records in key order, as a sequential {@code READ NEXT} loop would return them. */
    public Collection<R> inKeyOrder() {
        return Collections.unmodifiableCollection(records.values());
    }

    @Override
    public void close() {
        if (!writable) {
            return;
        }
        StringBuilder content = new StringBuilder();
        for (R record : records.values()) {
            content.append(formatter.apply(record)).append('\n');
        }
        try {
            Files.writeString(path, content, StandardCharsets.ISO_8859_1);
        } catch (IOException e) {
            throw Abend.fileStatus("ERROR CLOSING " + ddName + " FILE", "30");
        }
    }
}
