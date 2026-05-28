import duckdb, sys
con = duckdb.connect('data/kalshi.duckdb', read_only=True)
con.sql(sys.argv[1]).show()