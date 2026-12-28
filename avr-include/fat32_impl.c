#ifdef DRAGON_FAT32_H
static uint32_t fat_base, fat_total, fat_table, fat_data, fat_clusters, fat_root;
static uint32_t fat_start, fat_length, fat_pos, fat_walk, fat_index;
static uint8_t fat_spc, fat_mounted, fat_opened, fat_err;
static uint32_t fat_first_table,fat_fsize,fat_entry_sector,fat_free_sector;
static uint16_t fat_entry_offset,fat_free_offset,fat_reserved,fat_fsinfo,fat_backup;
static uint8_t fat_copies,fat_mirrored,fat_free_kind;
static uint32_t fat_cached;
static uint8_t fat_cache_valid;
static uint16_t fat_u16(uint16_t i) {
    return (uint16_t)SD_get(i) | ((uint16_t)SD_get(i+1)<<8);
}
static uint32_t fat_u32(uint16_t i) {
    return (uint32_t)fat_u16(i) | ((uint32_t)fat_u16(i+2)<<16);
}
static int fat_load(uint32_t s) {
    if (fat_cache_valid && s==fat_cached) return 1;
    fat_cache_valid=0;
    if (!SD_readBlock(s)) {fat_err=1;fat_mounted=0;return 0;}
    fat_cached=s;fat_cache_valid=1;return 1;
}
static int fat_valid(uint32_t c) {return c>=2 && c-2<fat_clusters;}
static int fat_boot(void) {
    return fat_u16(510)==0xaa55 && fat_u16(11)==512 && SD_get(13)>0
        && fat_u16(17)==0 && fat_u16(22)==0 && fat_u32(36)>0;
}
void FAT_close(void) {fat_opened=0;fat_pos=0;fat_length=0;}
int FAT_mount(void) {
    FAT_close();fat_mounted=0;fat_err=0;fat_cache_valid=0;fat_base=0;
    uint32_t partition=0;
    if (!fat_load(0) || fat_u16(510)!=0xaa55) return 0;
    if (!fat_boot()) {
        for (uint8_t i=0;i<4;i++) {
            uint16_t e=446+(uint16_t)i*16;
            int t=SD_get(e+4);
            if (t==0x0b || t==0x0c) {
                fat_base=fat_u32(e+8);partition=fat_u32(e+12);break;
            }
        }
        if (!fat_base || !partition || !fat_load(fat_base) || !fat_boot()) return 0;
    }
    fat_spc=SD_get(13);
    if (fat_spc>128 || (fat_spc&(fat_spc-1))) return 0;
    uint32_t reserved=fat_u16(14), fsize=fat_u32(36);
    uint8_t copies=SD_get(16);
    fat_total=fat_u16(19);
    if (!fat_total) fat_total=fat_u32(32);
    if (!reserved || !copies || copies>2 || fat_total<=reserved || fat_total>0xffffffffUL-fat_base) return 0;
    if (partition && fat_total>partition) return 0;
    if (fsize>(fat_total-reserved)/copies) return 0;
    uint32_t overhead=reserved+fsize*copies;
    fat_clusters=(fat_total-overhead)/fat_spc;
    if (fat_clusters<65525UL || fat_clusters>0x0fffffeeUL) return 0;
    if (fsize<(fat_clusters+129)/128) return 0;
    uint16_t flags=fat_u16(40);
    uint8_t active=0;
    if (flags&128) {active=flags&15;if (active>=copies) return 0;}
    if (fat_u16(42)!=0) return 0;
    fat_first_table=fat_base+reserved;fat_fsize=fsize;fat_copies=copies;fat_mirrored=!(flags&128);fat_reserved=reserved;
    fat_fsinfo=fat_u16(48);fat_backup=fat_u16(50);
    fat_table=fat_first_table+fsize*active;
    fat_data=fat_base+overhead;fat_root=fat_u32(44)&0x0fffffffUL;
    if (!fat_valid(fat_root)) return 0;
    fat_mounted=1;return 1;
}
int FAT_begin(uint8_t cs) {
    fat_mounted=0;FAT_close();
    return SD_begin(cs) && FAT_mount();
}
static uint32_t fat_next(uint32_t c) {
    if (!fat_valid(c) || !fat_load(fat_table+c/128)) {fat_err=1;return 0;}
    uint32_t n=fat_u32((uint16_t)(c%128)*4)&0x0fffffffUL;
    if (n>=0x0ffffff8UL) return 0;
    if (!fat_valid(n) || n==c) {fat_err=1;return 0;}
    return n;
}
static uint32_t fat_sector(uint32_t c,uint8_t s) {
    return fat_data+(c-2)*fat_spc+s;
}
static int fat_char(int c) {
    if (c>='a' && c<='z') c=c-32;
    if ((c>='A' && c<='Z') || (c>='0' && c<='9') || c=='_' || c=='-' || c=='~' || c=='$') return c;
    return 0;
}
static uint8_t fat_name[11];
static uint32_t fat_found, fat_found_size;
static uint8_t fat_attr;
static int fat_find(uint32_t cluster) {
    fat_free_kind=0;
    for (uint32_t steps=0;steps<fat_clusters && fat_valid(cluster);steps++) {
        for (uint8_t s=0;s<fat_spc;s++) {
            if (!fat_load(fat_sector(cluster,s))) return 0;
            for (uint16_t e=0;e<512;e+=32) {
                int first=SD_get(e),attr=SD_get(e+11);
                if (!first) {
                    // A following entry in this same sector can safely be set to end-of-directory.
                    // At the final slot, do not move the end marker without following-sector handling.
                    if (!fat_free_kind && e<480) {fat_free_kind=2;fat_free_sector=fat_cached;fat_free_offset=e;}
                    return 0;
                }
                if (first==229) {
                    if (!fat_free_kind) {fat_free_kind=1;fat_free_sector=fat_cached;fat_free_offset=e;}
                    continue;
                }
                if (attr&8) continue;
                uint8_t same=1;
                for (uint8_t i=0;i<11;i++) {if (SD_get(e+i)!=fat_name[i]) {same=0;break;}}
                if (!same) continue;
                fat_found=((uint32_t)fat_u16(e+20)<<16)|fat_u16(e+26);
                fat_found=fat_found&0x0fffffffUL;
                fat_found_size=fat_u32(e+28);fat_attr=attr;fat_entry_sector=fat_cached;fat_entry_offset=e;return 1;
            }
        }
        cluster=fat_next(cluster);
        if (!cluster) return 0;
    }
    fat_err=1;return 0;
}
static int fat_save(void) {
    if (!SD_writeBlock(fat_cached)) {fat_err=1;fat_cache_valid=0;fat_mounted=0;return 0;}
    return 1;
}
static void fat_put32(uint16_t off,uint32_t v) {
    SD_set(off,v);SD_set(off+1,v>>8);SD_set(off+2,v>>16);SD_set(off+3,v>>24);
}
static int fat_make_entry(void) {
    if (!fat_free_kind || fat_err || !fat_load(fat_free_sector)) return 0;
    uint16_t off=fat_free_offset;
    if (fat_free_kind==2) SD_set(off+32,0);
    for (uint8_t i=0;i<32;i++) SD_set(off+i,0);
    for (uint8_t i=0;i<11;i++) SD_set(off+i,fat_name[i]);
    SD_set(off+11,32);
    // A valid DOS date when no RTC date is supplied: 1980-01-01.
    SD_set(off+16,0x21);SD_set(off+18,0x21);SD_set(off+24,0x21);
    if (!fat_save()) return 0;
    fat_found=0;fat_found_size=0;fat_attr=32;fat_entry_sector=fat_free_sector;fat_entry_offset=off;
    return 1;
}
static int fat_open_path(const char *path,uint8_t create) {
    FAT_close();fat_err=0;fat_cache_valid=0;
    if (!fat_mounted || !path) return 0;
    if (*path=='/') path++;
    uint32_t dir=fat_root;
    while (*path) {
        for (uint8_t i=0;i<11;i++) fat_name[i]=' ';
        uint8_t n=0,ext=0,dot=0;
        while (*path && *path!='/') {
            int c=*path++;
            if (c=='.') {if (!n || dot) return 0;dot=1;continue;}
            c=fat_char(c);if (!c) return 0;
            if (dot) {if (ext>=3) return 0;fat_name[8+ext++]=c;}
            else {if (n>=8) return 0;fat_name[n++]=c;}
        }
        if (!n || (dot && !ext)) return 0;
        int found=fat_find(dir);
        if (*path=='/') {
            if (!found) return 0;
            if (!(fat_attr&16) || !fat_valid(fat_found)) return 0;
            dir=fat_found;path++;continue;
        }
        if (create) {if (found || !fat_make_entry()) return 0;}
        else if (!found) return 0;
        if (fat_attr&16 || (fat_found_size && !fat_valid(fat_found))) return 0;
        fat_start=fat_found;fat_length=fat_found_size;fat_pos=0;
        fat_walk=fat_start;fat_index=0;fat_opened=1;return 1;
    }
    return 0;
}
int FAT_open(const char *path) {return fat_open_path(path,0);}
int FAT_create(const char *path) {return fat_open_path(path,1);}
uint32_t FAT_size(void) {return fat_length;}
uint32_t FAT_position(void) {return fat_pos;}
int FAT_error(void) {return fat_err;}
int FAT_seek(uint32_t position) {
    if (!fat_opened || position>fat_length) return 0;
    fat_pos=position;return 1;
}
static int fat_locate(void) {
    if (!fat_mounted || !fat_opened || fat_pos>=fat_length || fat_err) return 0;
    uint32_t sec=fat_pos/512,idx=sec/fat_spc;
    if (idx>=fat_clusters) {fat_err=1;return 0;}
    if (idx<fat_index) {fat_walk=fat_start;fat_index=0;}
    while (fat_index<idx) {
        fat_walk=fat_next(fat_walk);fat_index++;
        if (!fat_walk) {fat_err=1;return 0;}
    }
    if (!fat_valid(fat_walk)) {fat_err=1;return 0;}
    return fat_load(fat_sector(fat_walk,sec%fat_spc));
}
int FAT_read(void) {
    if (!fat_locate()) return -1;
    int value=SD_get(fat_pos%512);fat_pos++;return value;
}
int FAT_overwrite(uint8_t v) {
    if ((fat_attr&1) || !fat_locate()) return 0;
    if (!SD_set(fat_pos%512,v) || !fat_save()) return 0;
    fat_pos++;return 1;
}
/* Invalidate optional allocation hints before changing the FAT. We do not trust
   FSInfo counts on mount; the allocation scan uses actual FAT entries. */
static int fat_hint(uint16_t off) {
    if (!off || off>=fat_reserved) return 1;
    if (!fat_load(fat_base+off)) return 0;
    if (fat_u32(0)!=0x41615252UL || fat_u32(484)!=0x61417272UL || fat_u32(508)!=0xaa550000UL) return 1;
    if (fat_u32(488)==0xffffffffUL && fat_u32(492)==0xffffffffUL) return 1;
    fat_put32(488,0xffffffffUL);fat_put32(492,0xffffffffUL);return fat_save();
}
static int fat_set_entry(uint32_t cluster,uint32_t value) {
    uint8_t copies=fat_mirrored?fat_copies:1;
    uint32_t start=fat_mirrored?fat_first_table:fat_table;
    for (uint8_t i=0;i<copies;i++) {
        if (!fat_load(start+fat_fsize*i+cluster/128)) return 0;
        uint16_t off=(uint16_t)(cluster%128)*4;
        uint32_t old=fat_u32(off);
        fat_put32(off,(old&0xf0000000UL)|value);
        if (!fat_save()) return 0;
    }
    return 1;
}
static uint32_t fat_allocate(void) {
    uint32_t free_cluster=0;
    for (uint32_t c=2;c-2<fat_clusters;c++) {
        if (!fat_load(fat_table+c/128)) return 0;
        if (!(fat_u32((uint16_t)(c%128)*4)&0x0fffffffUL)) {free_cluster=c;break;}
    }
    if (!free_cluster) return 0;
    if (!fat_hint(fat_fsinfo)) return 0;
    if (fat_backup && fat_fsinfo && (uint32_t)fat_backup+fat_fsinfo<fat_reserved && !fat_hint(fat_backup+fat_fsinfo)) return 0;
    if (!fat_set_entry(free_cluster,0x0fffffffUL)) return 0;
    // Reserve then initialize; a power loss can leak an allocation, never expose uninitialized data.
    for (uint8_t s=0;s<fat_spc;s++) {
        if (!fat_load(fat_sector(free_cluster,s))) return 0;
        for (uint16_t i=0;i<512;i++) SD_set(i,0);
        if (!fat_save()) return 0;
    }
    return free_cluster;
}
int FAT_append(uint8_t v) {
    if (!fat_mounted || !fat_opened || fat_err || (fat_attr&1) || fat_length==0xffffffffUL) return 0;
    uint32_t cluster=0;
    if (!fat_length) {
        // Empty files may already own an allocated first cluster.
        cluster=fat_start;
        if (!fat_valid(cluster)) {
            if (cluster) return 0;
            cluster=fat_allocate();if (!cluster) return 0;
        }
    } else {
        fat_pos=fat_length-1;
        if (!fat_locate()) return 0;
        cluster=fat_walk;
        if (fat_length%((uint32_t)fat_spc*512)==0) {
            uint32_t next=fat_next(cluster);
            if (fat_err) return 0;
            if (!next) {
                next=fat_allocate();if (!next) return 0;
                if (!fat_set_entry(cluster,next)) return 0;
            }
            cluster=next;
        }
    }
    if (!fat_load(fat_sector(cluster,(fat_length/512)%fat_spc))) return 0;
    if (!SD_set(fat_length%512,v) || !fat_save()) return 0;
    // Publish new length only after the data sector and any FAT entries are persisted.
    if (!fat_load(fat_entry_sector)) return 0;
    uint32_t first=fat_length?fat_start:cluster;
    SD_set(fat_entry_offset+20,first>>16);SD_set(fat_entry_offset+21,first>>24);
    SD_set(fat_entry_offset+26,first);SD_set(fat_entry_offset+27,first>>8);
    fat_put32(fat_entry_offset+28,fat_length+1);
    if (!fat_save()) return 0;
    fat_start=first;fat_length++;fat_pos=fat_length;fat_walk=cluster;fat_index=(fat_length-1)/((uint32_t)fat_spc*512);
    return 1;
}
#endif
