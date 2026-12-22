package lab.reconstruct.app.data.local

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import kotlinx.coroutines.flow.Flow

@Entity(tableName = "uploads")
data class UploadEntity(
    @PrimaryKey val id: String,
    val filename: String,
    val size: Long,
    val chunkSize: Int,
    val totalParts: Int,
    val receivedParts: Int,
    val receivedBytes: Long,
    val status: String,
    val localUri: String,
    val sha256: String?,
    val createdAt: Long,
    val lastActivityAt: Long,
)

@Entity(tableName = "jobs")
data class JobEntity(
    @PrimaryKey val id: String,
    val packageName: String?,
    val versionName: String?,
    val status: String,
    val stage: String,
    val progress: Int,
    val rebuildStatus: String,
    val zipSize: Long?,
    val zipSha256: String?,
    val updatedAt: Long,
)

@Entity(tableName = "downloads")
data class DownloadEntity(
    @PrimaryKey val jobId: String,
    val destinationUri: String,
    val fileName: String,
    val downloadedBytes: Long,
    val totalBytes: Long,
    val sha256: String?,
    val verified: Boolean,
    val status: String,
    val updatedAt: Long,
)

@Dao
interface UploadDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(entity: UploadEntity)

    @Query("SELECT * FROM uploads ORDER BY createdAt DESC")
    fun observeAll(): Flow<List<UploadEntity>>

    @Query("SELECT * FROM uploads WHERE id = :id")
    suspend fun find(id: String): UploadEntity?

    @Query("SELECT * FROM uploads WHERE id = :id")
    fun observe(id: String): Flow<UploadEntity?>

    @Query("DELETE FROM uploads WHERE id = :id")
    suspend fun delete(id: String)
}

@Dao
interface JobDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(entities: List<JobEntity>)

    @Query("SELECT * FROM jobs ORDER BY updatedAt DESC")
    fun observeAll(): Flow<List<JobEntity>>

    @Query("SELECT * FROM jobs WHERE id = :id")
    suspend fun find(id: String): JobEntity?

    @Query("DELETE FROM jobs WHERE id = :id")
    suspend fun delete(id: String)
}

@Dao
interface DownloadDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(entity: DownloadEntity)

    @Query("SELECT * FROM downloads WHERE jobId = :jobId")
    fun observe(jobId: String): Flow<DownloadEntity?>

    @Query("SELECT * FROM downloads WHERE jobId = :jobId")
    suspend fun find(jobId: String): DownloadEntity?
}

@Database(
    entities = [UploadEntity::class, JobEntity::class, DownloadEntity::class],
    version = 1,
    exportSchema = false,
)
abstract class LabDatabase : RoomDatabase() {
    abstract fun uploadDao(): UploadDao
    abstract fun jobDao(): JobDao
    abstract fun downloadDao(): DownloadDao

    companion object {
        fun build(context: Context): LabDatabase =
            Room.databaseBuilder(context, LabDatabase::class.java, "lab.db")
                .fallbackToDestructiveMigration()
                .build()
    }
}
